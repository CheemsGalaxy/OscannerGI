"""Walks an inventory bag: click each tile, wait for its card, scroll, never lose the row.

Works on any object with grab()/width/height (screen) and move/click/scroll_down/check (mouse),
so tests can run it against a simulated game. Distances are fractions of the window WIDTH,
because the game keeps the same tile size in 16:9 and 16:10.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import cv2
import numpy as np

from .capture import GameError
from .regions import Layout, detect

log = logging.getLogger(__name__)

COLUMNS = 8
STRIP_COLOR = (233, 229, 220)  # RGB of the '+20' strip under every tile
# Tile background just above the strip, RGB, measured on real screenshots
TILE_COLORS = {5: (178, 116, 48), 4: (135, 110, 175), 3: (97, 136, 170)}


@dataclass(frozen=True)
class Grid:
    """Tile geometry in pixels."""
    left: int
    pitch_x: float
    pitch_y: float
    tile_w: int
    strip_h: int
    to_center: int  # from strip centre up to tile centre
    top: int  # visible area
    bottom: int
    first_y: int  # strip centre of the first row when scrolled to the top

    @classmethod
    def of(cls, width: int, height: int, raised: int = 0) -> "Grid":
        """`raised`: how much higher this page starts than the artifact page, at 1920 wide."""
        def px(value: float) -> int:  # value measured at 1920 wide
            return round(value * width / 1920)
        return cls(left=px(117), pitch_x=146.4 * width / 1920, pitch_y=175.1 * width / 1920,
                   tile_w=px(123), strip_h=px(24), to_center=px(63), top=px(168 - raised),
                   bottom=height - px(122), first_y=px(318 - raised))

    def x(self, column: int) -> int:
        """Left edge of a tile."""
        return self.left + round(column * self.pitch_x)

    def clickable(self, strip_y: float) -> bool:
        return self.top + self.to_center * 1.3 < strip_y < self.bottom - self.strip_h * 1.5


@dataclass
class Tile:
    index: int
    row: int
    column: int
    card: np.ndarray
    suspicious: bool = False  # the card never changed after the click
    twin: bool = False  # its tile looks the same as the one before


def changed(a: np.ndarray, b: np.ndarray, pixels: int = 8) -> bool:
    if a.shape != b.shape:
        return True
    return int((cv2.absdiff(a, b).max(axis=2) > 24).sum()) > pixels


class Bag:
    SETTLE = 0.06  # the card text must stay unchanged this long before it is trusted
    SAME_ITEM = 0.35  # how long to wait for a change between two identical-looking tiles
    LOST_CLICK = 1.5  # how long to wait for a change otherwise

    def __init__(self, screen, mouse, raised: int = 0) -> None:
        self.screen, self.mouse = screen, mouse
        self.layout: Layout = detect(screen.width, screen.height)
        self.grid = Grid.of(screen.width, screen.height, raised)
        self.pixels_per_tick = 0.0
        self.skipped = 0

    # ---- waiting ----

    def _poll(self, done: Callable[[], bool], timeout: float) -> bool:
        end = time.monotonic() + timeout
        while True:
            self.mouse.check()
            if done():
                return True
            if time.monotonic() > end:
                return False
            time.sleep(0.004)

    # ---- reading the grid ----

    def _view(self) -> np.ndarray:
        g = self.grid
        return self.screen.grab(g.left, g.top, round(g.pitch_x * COLUMNS), g.bottom - g.top)

    def _strips(self, slice_: np.ndarray) -> list[float]:
        """Centres (window y) of full beige strips in a narrow vertical slice of a tile."""
        near = np.abs(slice_.astype(int) - np.array(STRIP_COLOR[::-1])).max(axis=2) <= 12
        solid = np.concatenate(([0], (near.mean(axis=1) > 0.9).astype(int), [0]))
        edges = np.flatnonzero(np.diff(solid))
        return [self.grid.top + (a + b - 1) / 2 for a, b in zip(edges[::2], edges[1::2])
                if 0.8 * self.grid.strip_h <= b - a <= 1.4 * self.grid.strip_h]

    def _slice(self, view: np.ndarray, column: int) -> np.ndarray:
        """Left part of the tiles, where the strip has no text."""
        x = self.grid.x(column) - self.grid.left
        return view[:, x + round(self.grid.tile_w * 0.06):x + round(self.grid.tile_w * 0.22)]

    def _snap(self, view: np.ndarray, near: float) -> float | None:
        """Exact strip position closest to `near`, by majority of the columns."""
        found = []
        for column in range(COLUMNS):
            for y in self._strips(self._slice(view, column)):
                offset = (y - near + self.grid.pitch_y / 2) % self.grid.pitch_y - self.grid.pitch_y / 2
                found.append(offset)
        return near + float(np.median(found)) if found else None

    def _wait_grid_still(self) -> np.ndarray:
        """Poll one narrow column until its strips stop moving."""
        g = self.grid
        x = g.x(2) + round(g.tile_w * 0.06)
        width = round(g.tile_w * 0.16)
        state: dict = {"rows": None, "since": 0.0}

        def still() -> bool:
            rows = self._strips(self.screen.grab(x, g.top, width, g.bottom - g.top))
            now = time.monotonic()
            if rows != state["rows"]:
                state.update(rows=rows, since=now)
            return now - state["since"] > 0.08
        self._poll(still, 3)
        return self._view()

    def _shift(self, before: np.ndarray, after: np.ndarray) -> float:
        """How far the content moved up, from 0 to 0.9 row.

        Steps are kept below one row, so even a bag full of identical rows has one answer.
        """
        height, limit = before.shape[0], round(self.grid.pitch_y * 0.9)
        slack = self.grid.strip_h // 4
        start, end = height // 2, height - self.grid.strip_h
        template = before[start:end]
        area = after[start - limit:end + slack]
        small = [cv2.resize(i, None, fx=0.5, fy=1, interpolation=cv2.INTER_AREA)
                 for i in (area, template)]
        score = cv2.matchTemplate(small[0], small[1], cv2.TM_SQDIFF_NORMED)[:, 0]
        return max(0.0, float(limit - np.argmin(score)))

    # ---- scrolling ----

    def _scroll(self, ticks: int) -> float:
        """Scroll and return the measured movement in pixels."""
        before = self._view()
        self.mouse.scroll_down(ticks)
        self._poll(lambda: changed(before, self._view(), 400), 0.8)
        return self._shift(before, self._wait_grid_still())

    def to_top(self) -> None:
        g = self.grid
        self.mouse.move(g.x(3) + g.tile_w // 2, g.first_y - g.to_center)
        while True:
            before = self._view()
            self.mouse.scroll_down(-60)
            moved = self._poll(lambda: changed(before, self._view(), 400), 0.4)
            view = self._wait_grid_still()
            if not moved or not changed(before, view, 400):
                return

    def _calibrate(self) -> float:
        """Learn the wheel step. Returns how far the content moved."""
        for _ in range(6):  # one tick at a time: a lost tick then reads as 0, never as half
            moved = self._scroll(1)
            if moved > 2:
                self.pixels_per_tick = moved
                log.debug("wheel step: %.1f px", self.pixels_per_tick)
                return moved
        raise GameError("Scrolling has no effect. If the game runs as administrator, "
                        "start the scanner as administrator too.")

    def _bring_up(self, y: float) -> float:
        """Scroll until the row at strip position y is near the top. Returns its new position."""
        while y - self.grid.first_y > max(self.pixels_per_tick, self.grid.pitch_y * 0.1):
            if not self.pixels_per_tick:
                moved = self._calibrate()
            else:
                step = min(y - self.grid.first_y, self.grid.pitch_y * 0.8)  # see _shift
                ticks = max(1, int(step / self.pixels_per_tick))
                moved = self._scroll(ticks)
            if moved < 2:
                break  # end of the bag
            y = self._snap(self._view(), y - moved) or y - moved
        return y

    # ---- walking ----

    def _card_box(self) -> tuple[int, int, int, int]:
        c, w, h = self.layout.card, self.screen.width, self.screen.height
        x, y = round(c.x * w), round(c.y * h)
        return x, y, round((c.x + c.w) * w) - x, round((c.y + c.h) * h) - y

    def _card(self) -> np.ndarray:
        return self.screen.grab(*self._card_box())

    def _text_only(self, card: np.ndarray) -> np.ndarray:
        """Hide the artwork, which may fade in after the text."""
        layout, (height, width) = self.layout, card.shape[:2]
        masked = card.copy()
        masked[round(layout.title.h * height):round((layout.level.y - 0.02) * height),
               round(0.56 * width):] = 0
        return masked

    def _next_card(self, before: np.ndarray, x: int, y: int, twin: bool) -> tuple[np.ndarray, bool]:
        """Click and return (card, really changed) once the text is new and steady."""
        old = self._text_only(before)
        state = {"card": before, "text": old, "since": time.monotonic(), "new": False}

        def ready() -> bool:
            card = self._card()
            text = self._text_only(card)
            now = time.monotonic()
            if changed(text, state["text"]):
                state.update(text=text, since=now, new=True)
            state["card"] = card
            return state["new"] and now - state["since"] >= self.SETTLE

        for _ in range(3):  # extra clicks cover ones the game missed
            self.mouse.click(x, y)
            if self._poll(ready, self.SAME_ITEM if twin else self.LOST_CLICK):
                return state["card"], True
        return state["card"], False

    def _tile_images(self, view: np.ndarray, column: int, strip_y: float) -> list[np.ndarray]:
        """The tile as it is, and shrunk back in case it is drawn enlarged (selected)."""
        g = self.grid
        x = g.x(column) - g.left + g.tile_w / 2
        y = strip_y - g.top - g.to_center
        images = []
        for scale in (1, 1.035):  # inner part only: the border may be outside the view
            half_w, half_h = g.tile_w * 0.45 * scale, g.tile_w * 0.55 * scale
            part = view[max(0, round(y - half_h)):round(y + half_h), round(x - half_w):round(x + half_w)]
            images.append(cv2.blur(cv2.resize(part, (54, 66), interpolation=cv2.INTER_AREA), (3, 3)))
        return images

    @staticmethod
    def _same_tile(a: list[np.ndarray], b: list[np.ndarray]) -> bool:
        return any(not changed(one, two, 80) for one in a for two in b)

    def _has_tile(self, view: np.ndarray, column: int, strip_y: float) -> bool:
        g = self.grid
        x, y = g.x(column) - g.left, round(strip_y) - g.top
        area = view[max(0, y - g.strip_h // 4):y + g.strip_h // 4,
                    x + round(g.tile_w * 0.06):x + round(g.tile_w * 0.22)]
        return bool(area.size) and float(np.abs(
            area.astype(int) - np.array(STRIP_COLOR[::-1])).max(axis=2).mean()) < 14

    def tile_rarity(self, view: np.ndarray, column: int, strip_y: float) -> int | None:
        """3, 4 or 5 from the tile background, None if unclear."""
        s = self.screen.width / 1920
        x, y = self.grid.x(column) - self.grid.left, round(strip_y) - self.grid.top
        area = view[max(0, y - round(57 * s)):max(1, y - round(22 * s)),
                    x + round(2 * s):x + max(round(8 * s), round(2 * s) + 1)]
        color = np.median(area.reshape(-1, 3), axis=0)[::-1]
        distance = {r: float(np.abs(color - np.array(c)).max()) for r, c in TILE_COLORS.items()}
        best = min(distance, key=distance.get)
        return best if distance[best] < 22 else None

    def walk(self, count: int, min_rarity: int = 1,
             is_item: Callable[[np.ndarray], bool] = lambda card: True) -> Iterator[Tile]:
        """Yield every tile's card, top to bottom, until `count` items were seen.

        Tiles whose background clearly shows a lower rarity are counted but not clicked.
        `is_item` filters out things that share the bag without being part of the count.
        """
        g = self.grid
        self.to_top()
        view = self._wait_grid_still()
        y = self._snap(view, g.first_y)
        if y is None or abs(y - g.first_y) > g.pitch_y * 0.2:
            raise GameError("No items found where the bag should be. "
                            "Open the bag in mouse and keyboard mode and clear any filter.")
        card = self._card()
        previous = None
        index = seen = dead = row = 0
        while seen < count:
            if row:
                y += g.pitch_y
                if not g.clickable(y):
                    y = self._bring_up(y)
                    if not g.clickable(y):
                        return
                    self.mouse.check()
                view = self._view()
                y = self._snap(view, y) or y
            for column in range(COLUMNS):
                if seen >= count:
                    return
                if not self._has_tile(view, column, y):
                    return  # first empty cell: end of the bag
                index += 1
                rarity = self.tile_rarity(view, column, y)
                if rarity and rarity < min_rarity:
                    seen += 1
                    self.skipped += 1
                    previous = None
                    continue
                tile = self._tile_images(view, column, y)
                twin = previous is not None and self._same_tile(tile, previous)
                first = index == 1  # normally already selected, so no change is expected
                card, fresh = self._next_card(card, g.x(column) + g.tile_w // 2,
                                              round(y) - g.to_center, twin or first)
                previous = tile
                dead = 0 if fresh or twin or first else dead + 1
                if dead >= 3:
                    raise GameError("Clicks have no effect. If the game runs as administrator, "
                                    "start the scanner as administrator too.")
                if is_item(card):
                    seen += 1
                yield Tile(index, row + 1, column + 1, card, not (fresh or first), twin)
            row += 1
