"""Runs a scan: the main thread navigates while worker threads read the cards."""
from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .capture import GameError
from .config import Config
from .mouse import Aborted
from .navigation import Bag
from .ocr import Ocr
from .parser import (Artifact, Character, Parser, Weapon, check_roster, is_artifact_card, link_owners, normalize,
                     read_artifact_card, read_weapon_card, trim_weapon, without_description)
from .roster import Roster, Sheet, TalentRows, build_character, read_talents
from .regions import ARTIFACT_TAB, ITEM_COUNT, WEAPON_TAB, Layout

log = logging.getLogger(__name__)
Progress = Callable[[str, int, int], None]  # stage, done, total


@dataclass
class Found:
    """One bag page."""
    total: int = 0  # as shown by the game
    items: list[tuple[str, Artifact | Weapon | Character]] = field(default_factory=list)  # (place, item)
    skipped: int = 0  # below the minimum rarity
    materials: int = 0  # ores and the like


@dataclass
class ScanResult:
    artifacts: Found | None = None  # None: not scanned
    weapons: Found | None = None
    characters: Found | None = None
    stopped: str = ""  # why the scan ended early
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Page:
    name: str
    tab: tuple[float, float]
    label: str  # attribute of the language layer
    trim: Callable
    read: Callable
    raised: int = 0  # see Grid.of


PAGES = {
    "artifacts": Page("artifacts", ARTIFACT_TAB, "BAG_ARTIFACTS", without_description,
                      read_artifact_card),
    "weapons": Page("weapons", WEAPON_TAB, "BAG_WEAPONS", trim_weapon, read_weapon_card,
                    raised=58),  # no filter row above the tiles
}
CHARACTERS = Page("characters", (0, 0), "", lambda picture, _: picture, read_talents)
OPEN_BAG = "Open your bag in the game (English UI, mouse and keyboard mode)."
OPEN_CHARACTERS = "Open the character screen in the game (English UI)."


class Reader:
    """Pool of OCR threads. Cards wait as PNG so a full bag fits in memory."""

    def __init__(self, layout: Layout, parser: Parser, workers: int,
                 save: Callable[[str, np.ndarray, bool], None] = lambda *_: None) -> None:
        self._layout, self._parser, self._save = layout, parser, save
        self._queue: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._cancelled = threading.Event()
        self.results: dict[tuple[str, int], Artifact | Weapon | TalentRows | Exception] = {}
        self._threads = [threading.Thread(target=self._work, daemon=True) for _ in range(workers)]
        for thread in self._threads:
            thread.start()

    def add(self, page: Page, index: int, card: np.ndarray) -> None:
        card = page.trim(card, self._layout)
        self._queue.put((page, index, cv2.imencode(".png", card, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1]))

    def _work(self) -> None:
        ocr = None
        while (job := self._queue.get()) is not None:
            page, index, data = job
            if self._cancelled.is_set():
                continue
            try:
                ocr = ocr or Ocr()
                result = page.read(cv2.imdecode(data, cv2.IMREAD_COLOR), self._layout, ocr,
                                   self._parser)
            except Exception as error:  # one bad card must not lose the whole scan
                result = error
            unsure = isinstance(result, Exception) or bool(result.warnings)
            self._save(f"{page.name}_{index:04}", data, unsure)
            with self._lock:
                self.results[page.name, index] = result

    def finish(self, on_wait: Callable[[], None]) -> None:
        """Wait for the remaining cards. on_wait may raise to give up."""
        for _ in self._threads:
            self._queue.put(None)
        try:
            for thread in self._threads:
                while thread.is_alive():
                    thread.join(0.2)
                    on_wait()
        except BaseException:
            self._cancelled.set()
            raise


def card_saver(folder: Path, everything: bool) -> Callable[[str, np.ndarray, bool], None]:
    """Keeps pictures of cards that had a warning, or of all cards. They do not show the UID."""
    def save(name: str, png: np.ndarray, unsure: bool) -> None:
        if everything or unsure:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                png.tofile(folder / f"{name}.png")
            except OSError as error:
                log.debug("card picture not saved: %s", error)
    return save


def read_count(screen, ocr: Ocr, parser: Parser, page: str = "artifacts") -> int | None:
    """Item count from 'Artifacts 444/2700', or None if another page is open."""
    box = ITEM_COUNT
    # The header is anchored to the top and scales with the width.
    unit = screen.width / 16 * 9
    text = ocr.single(screen.grab(round(box.x * screen.width), round(box.y * unit),
                                  round(box.w * screen.width), round(box.h * unit)))
    log.debug("item count text: %r", text)
    found = re.search(r"(\d+)\s*/\s*\d+", text)
    label = re.sub(r"\d", "", normalize(text.split("/")[0]))
    if not found or parser.match(label, {getattr(parser.lang, PAGES[page].label): True}) is None:
        return None
    return int(found[1])


def open_page(screen, mouse, bag: Bag, ocr: Ocr, parser: Parser, page: Page) -> int:
    """Make sure the page is open. Returns its item count."""
    found = [read_count(screen, ocr, parser, page.name)]

    def ready() -> bool:
        found[0] = read_count(screen, ocr, parser, page.name)
        return found[0] is not None
    if found[0] is None:
        mouse.click(round(page.tab[0] * screen.width), round(page.tab[1] * screen.width / 16 * 9))
        bag._poll(ready, 3)
    if found[0] is None:
        raise GameError(f"Could not open the {page.name} page. Open your bag in the game first "
                        "(English UI), then start the scan. If the game runs as administrator, "
                        "start the scanner as administrator too.")
    return found[0]


def scan(screen, mouse, parser: Parser, config: Config, pages: tuple[str, ...] | None = None,
         progress: Progress = lambda *_: None, cancel: Callable[[], bool] = lambda: False,
         workers: int | None = None,
         save: Callable[[str, np.ndarray, bool], None] = lambda *_: None,
         patience: float = 180) -> ScanResult:
    """Scan bag pages and characters. The user opens each screen; `patience` is how long to wait
    for that, in seconds. An early stop still returns everything captured so far."""
    if pages is None:
        pages = tuple(p for p in (*PAGES, "characters") if getattr(config, f"scan_{p}"))
    result = ScanResult()
    layout = Bag(screen, mouse).layout
    reader = Reader(layout, parser, workers or min(3, max(1, (os.cpu_count() or 2) - 1)), save)
    places: dict[tuple[str, int], str] = {}
    doubtful: set[tuple[str, int]] = set()

    def capture(page: Page) -> None:
        bag = Bag(screen, mouse, page.raised)
        total = open_page(screen, mouse, bag, ocr, parser, page)
        found = Found(total)
        setattr(result, page.name, found)
        log.info("The bag shows %d %s", total, page.name)
        started, captured = time.monotonic(), 0
        artifacts = page.name == "artifacts"
        # Low-rarity weapons are clicked too: only the card tells whether someone holds them.
        # Ores are sorted out after reading, so a weapon can never be dropped here.
        tiles = bag.walk(total, config.min_artifact_rarity if artifacts else 1,
                         (lambda card: is_artifact_card(card, layout)) if artifacts
                         else (lambda card: True))
        try:
            for tile in tiles:
                if artifacts and not is_artifact_card(tile.card, layout):
                    continue
                captured += 1
                places[page.name, tile.index] = f"row {tile.row}, column {tile.column}"
                # Equal unequipped weapons are common and look equal, so those are no surprise.
                if tile.suspicious and (artifacts or not tile.twin):
                    doubtful.add((page.name, tile.index))
                reader.add(page, tile.index, tile.card)
                progress(f"Capturing {page.name}", captured + bag.skipped, total)
        finally:
            found.skipped = bag.skipped
            log.info("Captured %d %s in %.0f s", captured, page.name, time.monotonic() - started)

    sheets: dict[int, Sheet] = {}

    def capture_characters() -> None:
        started = time.monotonic()
        result.characters = Found()
        try:
            for sheet in Roster(screen, mouse, ocr, parser).walk():
                sheets[sheet.index] = sheet
                places["characters", sheet.index] = sheet.title
                result.characters.total = sheet.index
                reader.add(CHARACTERS, sheet.index, sheet.picture)
                sheet.picture = None  # kept as PNG by the reader
                progress("Capturing characters", sheet.index, 0)
        finally:
            log.info("Captured %d characters in %.0f s", len(sheets), time.monotonic() - started)

    def bag_open() -> bool:
        return any(read_count(screen, ocr, parser, page) is not None for page in PAGES)

    def characters_open() -> bool:
        return bool(Roster(screen, mouse, ocr, parser).title())

    def wait_for(is_open: Callable[[], bool], request: str) -> bool:
        """The user has the mouse here, so using it does not stop the scan."""
        if is_open():
            return True
        log.info(request, extra={"attention": True})
        end = time.monotonic() + patience
        while time.monotonic() < end:
            if cancel():
                raise Aborted("stopped by you")
            time.sleep(0.3)
            if is_open():
                return True
        return False

    try:
        ocr = Ocr()
        stages = []
        if bag_pages := [p for p in pages if p in PAGES]:
            stages.append((bag_open, OPEN_BAG, lambda: [capture(PAGES[p]) for p in bag_pages]))
        if "characters" in pages:
            stages.append((characters_open, OPEN_CHARACTERS, capture_characters))
        if len(stages) == 2 and characters_open():
            stages.reverse()  # start with what is already on screen
        for is_open, request, run in stages:
            if not wait_for(is_open, request):
                result.notes.append(f"skipped, not opened in time: {request}")
                continue
            mouse.wait_until_idle()
            run()
        if not places and result.notes:
            raise GameError(result.notes[0])
    except Aborted as reason:
        log.info("Stopped after %d cards: %s", len(places), reason)
        result.stopped = str(reason)
    except GameError as reason:
        if not places:
            reader.finish(lambda: None)
            raise
        result.stopped = str(reason)

    def waiting() -> None:
        progress("Reading", len(reader.results), len(places))
        if cancel():
            raise Aborted("cancelled while reading")
    try:
        reader.finish(waiting)
    except Aborted as reason:
        result.stopped = result.stopped or str(reason)
    _collect(result, reader.results, places, doubtful, config, sheets, parser)
    return result


def _collect(result: ScanResult, read: dict, places: dict, doubtful: set, config: Config,
             sheets: dict[int, Sheet], parser: Parser) -> None:
    """Sort what was read into the result and check it as a whole."""
    failed = {"artifacts": 0, "weapons": 0, "characters": 0}
    for (page, index), item in sorted(read.items()):
        found, place = getattr(result, page), places[page, index]
        if isinstance(item, Exception):
            result.notes.append(f"{page}, {place}: could not be read ({item})")
            failed[page] += 1
            continue
        if isinstance(item, TalentRows):
            sheet = sheets[index]
            person = build_character(sheet.title, sheet.level_text, sheet.constellation, item, parser)
            found.items.append((place, person))
            continue
        if isinstance(item, Weapon) and not item.is_weapon:
            found.materials += 1
            log.info("Not a weapon: %s, '%s'", place, item.name)
            continue
        if (page, index) in doubtful:
            item.warnings.append(f"identical to the previous {page[:-1]}: "
                                 "a real duplicate, or a missed click")
        found.items.append((place, item))
    if result.weapons and not result.stopped:
        owners = {a.location for _, a in result.artifacts.items} if result.artifacts else set()
        result.notes += link_owners(result.weapons.items, owners)
    elif result.weapons:
        result.notes += link_owners(result.weapons.items, set())
    if result.characters:
        _check_characters(result)
    for page in PAGES:
        found = getattr(result, page)
        if not found or result.stopped:
            continue
        seen = len(found.items) + found.skipped + failed[page]
        # It is not known whether the game counts ores, so accept both.
        if not seen <= found.total <= seen + found.materials:
            result.notes.append(f"the game shows {found.total} {page} but {seen} were found "
                                "(is a filter active?)")
    if result.weapons:  # last, so the checks above still see every weapon
        keep = [(p, w) for p, w in result.weapons.items
                if w.equipped or w.rarity >= config.min_weapon_rarity]
        result.weapons.skipped = len(result.weapons.items) - len(keep)
        result.weapons.items = keep


def _check_characters(result: ScanResult) -> None:
    people = [c for _, c in result.characters.items]
    result.characters.skipped = sum(not c.supported for c in people)
    if any(c.key == "Tartaglia" and c.ascension >= 4 for c in people):
        result.notes.append("Tartaglia raises the normal attack level shown for his party by 1: check "
                            "the auto level of the characters in his party")
    if result.stopped:
        return
    owners = [None if page is None else {item.location for _, item in page.items}
              for page in (result.weapons, result.artifacts)]
    result.notes += check_roster(people, *owners)
