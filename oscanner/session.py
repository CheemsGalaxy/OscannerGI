"""One complete scan, from finding the game to the written file. Used by the window and command line."""
from __future__ import annotations

import ctypes
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2

from . import __version__, exporter, gamedata
from .config import Config
from .parser import Parser
from .regions import detect

log = logging.getLogger(__name__)
Progress = Callable[[str, int, int], None]  # stage, done, total


@dataclass
class Outcome:
    path: Path | None = None
    counts: dict[str, int] = field(default_factory=dict)  # exported, per category
    warnings: list[str] = field(default_factory=list)
    stopped: str = ""  # why the file is incomplete
    error: str = ""  # why there is no file


def run(config: Config, folder: Path, progress: Progress = lambda *_: None,
        cancelled: Callable[[], bool] = lambda: False, pages: tuple[str, ...] | None = None,
        output: Path | None = None, save_cards: bool = False) -> Outcome:
    """Scan and keep a log, so a failed run can be explained afterwards. Never raises."""
    folder.mkdir(exist_ok=True)
    handler = logging.FileHandler(folder / "last_scan.log", mode="w", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger().setLevel("INFO")
    logging.getLogger().addHandler(handler)
    try:
        return _run(config, folder, progress, cancelled, pages, output, save_cards)
    except Exception as error:
        log.exception("Unexpected error")
        return Outcome(error=f"Unexpected error: {error!r}")
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()


def save_view(window, folder: Path) -> None:
    """Keep what the game showed when a scan failed."""
    try:
        view = window.grab(0, 0, window.width, window.height)
        cv2.imencode(".png", view)[1].tofile(folder / "last_error.png")
        log.info("Saved the game view to %s", folder / "last_error.png")
    except Exception as error:
        log.info("Could not save the game view: %s", error)


def _run(config: Config, folder: Path, progress: Progress, cancelled: Callable[[], bool],
         pages: tuple[str, ...] | None, output: Path | None, save_cards: bool) -> Outcome:
    from .capture import GameError, GameWindow
    from .mouse import Aborted, Mouse, f12_pressed
    from .scanner import card_saver, scan as scan_bag

    names = gamedata.load(config.language, update=config.auto_update)
    parser = Parser(names, config)
    window = None
    admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    log.info("Oscanner %s, administrator: %s", __version__, admin)
    if not admin:
        log.info("Note: not running as administrator. Genshin normally does, and then ignores "
              "clicks from this scanner. Close it and choose 'Run as administrator'.")
    try:
        window = GameWindow()
        window.cancelled = cancelled
        window.focus()
        try:
            detect(window.width, window.height)
        except ValueError as error:
            raise GameError(str(error)) from None
        log.info("Game window %dx%d at %d,%d", window.width, window.height, window.left, window.top)
        mouse = Mouse(window)
        mouse.cancelled = cancelled
        mouse.start()

        def on_progress(stage: str, done: int, total: int) -> None:
            if stage == "Reading":
                mouse.stop()  # clicking is over, the mouse is free again
            progress(stage, done, total)
        cards = folder / "cards" / f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
        start = time.perf_counter()
        try:
            result = scan_bag(window, mouse, parser, config, pages, on_progress,
                              lambda: f12_pressed() or cancelled(), save=card_saver(cards, save_cards))
        finally:
            mouse.stop()
    except (GameError, Aborted) as error:
        log.error("%s", error)
        if window:
            save_view(window, folder)
        return Outcome(error=str(error))
    log.info(f"Done in {time.perf_counter() - start:.0f} s")
    lines = list(result.notes)
    export: dict[str, list] = {}
    for page in ("artifacts", "weapons", "characters"):
        found = getattr(result, page)
        if not found:
            continue
        items = export[page] = []
        for place, item in found.items:
            name = (f"{item.set_key or 'unknown set'} {item.slot}" if page == "artifacts"
                    else item.key or item.name)
            lines += [f"{page}, {place} ({name}): {w}" for w in item.warnings]
            if page == "artifacts" and item.rarity < config.min_artifact_rarity:
                found.skipped += 1
            elif item.complete:
                items.append(item)
            elif page != "characters" or item.supported:
                lines.append(f"{page}, {place}: incomplete, NOT exported")
    good = exporter.build_good(**export)
    lines += [f"invalid: {p}" for p in exporter.validate(good, names["go"])]
    path = exporter.write(good, output, folder, partial=bool(result.stopped))
    if lines:
        path.with_suffix(".warnings.txt").write_text("\n".join(lines), encoding="utf-8")
    for line in lines:
        log.info(" ! %s", line)
    for page, items in export.items():
        found = getattr(result, page)
        if page == "characters":
            log.info(f"{len(items)} of {found.total} characters exported, {found.skipped} not "
                     "supported by Genshin Optimizer")
            continue
        extra = f", {found.materials} ores ignored" if found.materials else ""
        log.info(f"{len(items)} of {found.total} {page} exported, {found.skipped} below "
                 f"{getattr(config, f'min_{page[:-1]}_rarity')} stars{extra}")
    if "weapons" in export:
        log.info(f"{sum(bool(w.location) for w in export['weapons'])} weapons linked to a character")
    if result.stopped:
        log.info(f"STOPPED EARLY: {result.stopped}. This file is incomplete; importing it can make "
                 "Genshin Optimizer treat the missing items as gone.")
    log.info("Finished -> %s", path)
    return Outcome(path, {page: len(items) for page, items in export.items()}, lines, result.stopped)
