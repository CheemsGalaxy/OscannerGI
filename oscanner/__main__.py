"""No arguments: the window. Command line: python -m oscanner scan | images <folder or files>"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from . import exporter, gamedata, session
from .config import Config, app_dir
from .ocr import Ocr
from .parser import Parser, read_artifact_window


def read_image(path: Path) -> np.ndarray | None:
    # cv2.imread cannot open non-ASCII Windows paths
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def images(args: argparse.Namespace) -> int:
    config = Config.load()
    names = gamedata.load(config.language, update=config.auto_update and not args.offline)
    files = [f for p in args.paths for f in
             (sorted(x for x in p.iterdir() if x.suffix.lower() in (".png", ".jpg", ".jpeg"))
              if p.is_dir() else [p])]
    if not files:
        print("No images found")
        return 1
    ocr, parser, items = Ocr(), Parser(names, config), []
    for file in files:
        start = time.perf_counter()
        try:
            window = read_image(file)
            if window is None:
                raise ValueError("not a readable image")
            item = read_artifact_window(window, ocr, parser)
        except (OSError, ValueError) as error:
            print(f"{file.name}: SKIPPED, {error}")
            continue
        subs = ", ".join(f"{s.key} {s.value:g}{'' if s.active else ' (inactive)'}"
                         for s in item.substats)
        print(f"{file.name}: {item.rarity}* {item.set_key or '?'} {item.slot or '?'} +{item.level} "
              f"{item.main_stat or '?'} [{subs}] owner={item.location or '-'} lock={item.lock} "
              f"({(time.perf_counter() - start) * 1000:.0f} ms)")
        for warning in item.warnings:
            print(f"   ! {warning}")
        if item.rarity < config.min_artifact_rarity:
            print(f"   - below the {config.min_artifact_rarity}-star minimum, not exported")
        elif not item.complete:
            print("   - incomplete, not exported")
        else:
            items.append(item)
    good = exporter.build_good(items)
    problems = exporter.validate(good, names["go"])
    for problem in problems:
        print("INVALID:", problem)
    print(f"{len(items)}/{len(files)} artifacts ->",
          exporter.write(good, args.output, app_dir() / "output"))
    return 1 if problems else 0


def scan(args: argparse.Namespace) -> int:
    config = Config.load()
    config.auto_update = config.auto_update and not args.offline

    def progress(stage: str, done: int, total: int) -> None:
        print(f"\r{stage} {done}{f'/{total}' if total else ''}   ", end="", flush=True)
    outcome = session.run(config, app_dir() / "output", progress,
                          pages=(args.only,) if args.only else None,
                          output=args.output, save_cards=args.save_cards)
    return 1 if outcome.error or outcome.stopped else 0


def main() -> int:
    if len(sys.argv) == 1:
        from .gui import main as window
        return window()
    if sys.stdout is None:  # the .exe has no console
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    logging.basicConfig(level="INFO", format="%(message)s", stream=sys.stdout)
    sys.stdout.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser(prog="oscanner")
    commands = cli.add_subparsers(required=True)
    command = commands.add_parser("images", help="read artifact screenshots")
    command.add_argument("paths", nargs="+", type=Path)
    command.add_argument("-o", "--output", type=Path)
    command.add_argument("--offline", action="store_true", help="do not check for new name lists")
    command.set_defaults(run=images)
    command = commands.add_parser("scan", help="scan the bag and characters in the running game")
    command.add_argument("--only", choices=("artifacts", "weapons", "characters"),
                         help="scan just this")
    command.add_argument("--save-cards", action="store_true",
                         help="keep a picture of every card, not only of unclear ones")
    command.add_argument("-o", "--output", type=Path)
    command.add_argument("--offline", action="store_true", help="do not check for new name lists")
    command.set_defaults(run=scan)
    args = cli.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
