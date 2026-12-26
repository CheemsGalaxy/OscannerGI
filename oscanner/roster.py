"""Walks the character screen: reads each character's level and constellation, captures talents.

Clicks only the Attributes, Constellation and Talents tabs and the next-character arrow, never
anything that could spend materials. Positions were measured on real 1280x720 screenshots.
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import cv2
import numpy as np
from rapidfuzz import fuzz

from .capture import GameError
from .ocr import Ocr
from .parser import Character, Parser, normalize

log = logging.getLogger(__name__)

# x0, y0, x1, y1 in a 1280 wide window, from the top
TITLE = (90, 14, 312, 50)  # 'Cryo / Anastasya'
PANEL = (970, 84, 1205, 166)  # name, stars, 'Level 90 / 90'
LEVEL = (974, 139, 1125, 161)  # the experience points to the right are left out
TALENTS = (900, 80, 1140, 400)
TAB_ATTRIBUTES, TAB_CONSTELLATION, TAB_TALENTS = (150, 102), (170, 242), (140, 288)
# Centred vertically, so these move down in 16:10
NODES = ((1013, 184), (1050, 258), (1073, 332), (1073, 406), (1049, 481), (1001, 555))
NEXT = (1230, 360)
LEVEL_PATTERN = r"(?<!\d)(\d{1,3})(?:\W*[/|]\W*|\s1\s)(\d{2,3})(?!\d)"  # a thin slash can look like a 1


@dataclass
class Sheet:
    """What the screen showed for one character."""
    index: int
    title: str
    level_text: str
    constellation: int | None
    picture: np.ndarray  # everything read, as one image; ends with two talent captures


@dataclass
class TalentRows:
    levels: list[int] = field(default_factory=list)  # top to bottom: auto, skill, burst
    raised: list[bool] = field(default_factory=list)  # shown in light blue: constellation bonus
    warnings: list[str] = field(default_factory=list)


def _level_labels(part: np.ndarray) -> list[tuple[np.ndarray, bool]]:
    """(crop, is light blue) of every 'Lv. 9'. They are brighter than the talent names."""
    part = cv2.resize(part, (240, 320), interpolation=cv2.INTER_AREA)
    blue, green, red = cv2.split(part[:, 186:236].astype(int))
    raised = (blue > 215) & (green > 215) & (red < 140)
    bright = raised | ((red > 218) & (green > 211) & (blue > 193))
    filled = np.concatenate(([0], (bright.sum(axis=1) > 0).astype(int), [0]))
    rows: list[list[int]] = []
    edges = np.flatnonzero(np.diff(filled))
    for top, bottom in zip(edges[::2], edges[1::2]):
        if rows and top - rows[-1][1] <= 1:
            rows[-1][1] = bottom
        else:
            rows.append([top, bottom])
    return [(part[max(0, top - 3):bottom + 3, 186:240], bool(raised[top:bottom].sum() > 15))
            for top, bottom in rows if 7 <= bottom - top <= 18 and bright[top:bottom].sum() >= 20]


def read_talents(picture: np.ndarray, _layout, ocr: Ocr, _parser: Parser) -> TalentRows:
    """Levels from the picture of a Sheet. The second capture is used if the first is unclear."""
    height = round(picture.shape[1] * (TALENTS[3] - TALENTS[1]) / (TALENTS[2] - TALENTS[0]))
    for part in (picture[-2 * height:-height], picture[-height:]):
        found = [(re.search(r"[LI1l][vyu]\W*(\d{1,2})\W*$", ocr.single(crop), re.I), raised)
                 for crop, raised in _level_labels(part)]
        levels = [(int(match[1]), raised) for match, raised in found if match]
        if len(levels) == 3:
            return TalentRows([v for v, _ in levels], [r for _, r in levels])
    return TalentRows(warnings=[f"{len(levels)} talent levels found instead of 3"])


def build_character(title: str, level_text: str, constellation: int | None,
                    talents: TalentRows, parser: Parser) -> Character:
    kinds = ("auto", "skill", "burst")
    item = parser.character(title, level_text, constellation, dict(zip(kinds, talents.levels)))
    boosts = parser.kits.get(item.owner_key, {}).get(item.element, {}).get("boosts", [])
    expected = set(boosts[:(item.constellation >= 3) + (item.constellation >= 5)])
    seen = {kind for kind, raised in zip(kinds, talents.raised) if raised}
    if item.talents and seen != expected:
        item.warnings.append(f"constellation {item.constellation} does not fit the raised talents "
                             f"({', '.join(sorted(seen)) or 'none'}): talents left out")
        item.talents = {}
    return item


class Roster:
    def __init__(self, screen, mouse, ocr: Ocr, parser: Parser) -> None:
        self.screen, self.mouse, self.ocr, self.parser = screen, mouse, ocr, parser
        self.unit = screen.width / 1280
        self.drop = (screen.height - screen.width * 9 / 16) / 2  # for vertically centred parts

    # ---- pixels ----

    def _grab(self, area: tuple[int, int, int, int]) -> np.ndarray:
        x0, y0, x1, y1 = (round(v * self.unit) for v in area)
        return self.screen.grab(x0, y0, x1 - x0, y1 - y0)

    def _click(self, point: tuple[int, int], centred: bool = False) -> None:
        self.mouse.click(round(point[0] * self.unit),
                         round(point[1] * self.unit + (self.drop if centred else 0)))

    def _nodes(self) -> np.ndarray:
        """The six constellation icons side by side, each 61x61."""
        half = round(30 * self.unit)
        tiles = []
        for x, y in NODES:
            cx, cy = round(x * self.unit), round(y * self.unit + self.drop)
            tile = self.screen.grab(cx - half, cy - half, 2 * half + 1, 2 * half + 1)
            tiles.append(cv2.resize(tile, (61, 61), interpolation=cv2.INTER_AREA))
        return np.hstack(tiles)

    def _poll(self, done, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while True:
            self.mouse.check()
            if done():
                return True
            if time.monotonic() > end:
                return False
            time.sleep(0.01)

    # ---- reading ----

    def title(self) -> str:
        """'Cryo / Anastasya', or '' if this is not the character screen."""
        text = self.ocr.single(self._grab(TITLE))
        element, slash, name = text.partition("/")
        known = self.parser.match(element, self.parser.lang.ELEMENTS)
        return f"{element.strip()} / {name.strip()}" if slash and known and normalize(name) else ""

    def _same(self, one: str, two: str) -> bool:
        """Same character? Allows for a stray character from the moving background."""
        keys = [self.parser.owners.get(normalize(t.partition("/")[2])) for t in (one, two)]
        if all(keys) and keys[0] != keys[1]:
            return False
        return fuzz.ratio(normalize(one), normalize(two)) >= 92

    def _level_text(self) -> str:
        """'80/90', or '' if no possible pair of numbers was read."""
        image = self._grab(LEVEL)
        for attempt in (lambda: [self.ocr.single(_without_background(image))],
                        lambda: [self.ocr.single(image)],
                        # a long name moves the level down
                        lambda: [line.text for line in self.ocr.lines(self._grab(PANEL))]):
            for text in attempt():
                found = re.search(LEVEL_PATTERN, text)
                if found and self.parser.character_level(int(found[1]), int(found[2]))[1] >= 0:
                    return f"{found[1]}/{found[2]}"
        return ""

    def _talents_ready(self) -> bool:
        """True once the constellation icons are gone and the level text stands still."""
        def text() -> np.ndarray:
            return self._grab((1090, 85, 1132, 265)).min(axis=2) > 200
        if constellation(self._nodes()) is not None:
            return False
        before = text()
        time.sleep(0.12)
        after = text()
        both, either = (before & after).sum(), (before | after).sum()
        return before.sum() > 60 * self.unit ** 2 and both > 0.85 * either

    def _sheet(self, index: int, title: str) -> Sheet:
        level = [""]

        def has_level() -> bool:
            level[0] = self._level_text()
            return bool(level[0])
        self._click(TAB_ATTRIBUTES)
        if not self._poll(has_level, 2):
            self._click(TAB_ATTRIBUTES)  # the first click may have been missed
            self._poll(has_level, 2)
        panel = self._grab(PANEL)

        seen: list[int | None] = [None]

        def nodes_steady() -> bool:
            now = constellation(self._nodes())
            steady = now is not None and now == seen[0]
            seen[0] = now
            if not steady:
                time.sleep(0.1)
            return steady
        self._click(TAB_CONSTELLATION)
        if not self._poll(nodes_steady, 2):
            self._click(TAB_CONSTELLATION)
            self._poll(nodes_steady, 2)
        nodes = self._nodes()

        self._click(TAB_TALENTS)
        if not self._poll(self._talents_ready, 2):
            self._click(TAB_TALENTS)
            self._poll(self._talents_ready, 2)
        first = self._grab(TALENTS)
        end = time.monotonic() + 0.2  # sparkles in the background have moved on by then
        self._poll(lambda: time.monotonic() > end, 1)
        second = self._grab(TALENTS)

        width = first.shape[1]
        heads = [cv2.resize(p, (width, round(p.shape[0] * width / p.shape[1])),
                            interpolation=cv2.INTER_AREA) for p in (self._grab(TITLE), panel, nodes)]
        return Sheet(index, title, level[0], seen[0], np.vstack([*heads, first, second]))

    # ---- walking ----

    def walk(self, limit: int = 250) -> Iterator[Sheet]:
        """Yield every character once, until the first one comes around again."""
        title = self.title()
        if not title:
            raise GameError("Open the character screen in the game first (English UI).")
        first = title
        for index in range(1, limit + 1):
            for _ in range(3):
                sheet = self._sheet(index, title)
                now = self.title()
                if not now or self._same(now, title):
                    break
                log.info("Title changed from '%s' to '%s': reading again", title, now)
                title = now  # the page moved on while it was read
            yield sheet
            old, new = title, [""]

            def moved() -> bool:
                now = self.title()
                steady = bool(now and new[0]) and self._same(now, new[0]) and not self._same(now, old)
                new[0] = now
                return steady
            for _ in range(3):
                # Click again only if the old character is still there, or one would be skipped
                if not new[0] or self._same(new[0], old):
                    self._click(NEXT, centred=True)
                if self._poll(moved, 3):
                    break
            else:
                if not self.title():
                    raise GameError("The character screen was closed or could not be read.")
                raise GameError("The next character did not open. If the game runs as "
                                "administrator, start the scanner as administrator too.")
            title = new[0]
            if self._same(title, first):
                return


def _without_background(image: np.ndarray) -> np.ndarray:
    """Dark text on white. The greyed '/ 40' is otherwise lost on the coloured background."""
    light = image.min(axis=2)
    size = max(3, round(9 * image.shape[0] / 22)) | 1
    behind = cv2.GaussianBlur(cv2.morphologyEx(light, cv2.MORPH_OPEN, np.ones((size, size), np.uint8)),
                              (0, 0), size / 2)
    text = np.clip((light.astype(int) - behind) * 3, 0, 255).astype(np.uint8)
    return cv2.cvtColor(255 - text, cv2.COLOR_GRAY2BGR)


def constellation(nodes: np.ndarray) -> int | None:
    """Number of unlocked icons, or None if this is not a finished constellation page."""
    yy, xx = np.mgrid[-30:31, -30:31]
    distance = np.hypot(xx, yy)
    states = []
    for n in range(6):
        tile = nodes[:, n * 61:(n + 1) * 61]
        light, color = tile.min(axis=2), tile.max(axis=2)  # the ring takes the element's colour
        ring = max(float((color[np.abs(distance - r) <= 1] > 225).mean()) for r in range(19, 28))
        padlock = float((light[26:38, 24:37] > 190).mean())
        dark = float((color[(distance > 12) & (distance < 19)] < 90).mean())
        if ring > 0.7:
            states.append(True)
        elif ring < 0.35 and padlock > 0.6 and dark > 0.5:
            states.append(False)
        else:
            return None
    count = sum(states)
    return count if states == [True] * count + [False] * (6 - count) else None
