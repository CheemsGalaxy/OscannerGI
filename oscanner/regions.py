"""Screen regions as window/card fractions. Values from Inventory Kamera (MIT)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    def crop(self, image: np.ndarray) -> np.ndarray:
        height, width = image.shape[:2]
        x0, y0 = round(self.x * width), round(self.y * height)
        return image[y0:max(y0 + 1, round((self.y + self.h) * height)),
                     x0:max(x0 + 1, round((self.x + self.w) * width))]


@dataclass(frozen=True)
class Layout:
    card: Box  # inside the window; everything below is inside the card
    title: Box
    main: Box  # main stat name
    body: Box  # slot, main stat, level, substats, set name
    level: Box
    lock: Box
    owner: Box
    refinement: Box  # weapons only: the small box with the number
    weapon_level: Box
    weapon_lock: Box  # further right: weapons have no second button


LAYOUTS = {
    "16:9": Layout(
        card=Box(0.6807, 0.1102, 0.2573, 0.7787),
        title=Box(0, 0, 1, 0.07),
        main=Box(0.0405, 0.1722, 0.55, 0.0416),
        body=Box(0, 0.07, 1, 0.65),
        level=Box(0.0506, 0.3634, 0.1417, 0.0416),
        lock=Box(0.75, 0.353, 0.0955, 0.055),
        owner=Box(0.15, 0.938, 0.85, 0.062),
        refinement=Box(0.058, 0.417, 0.074, 0.038),
        weapon_level=Box(0.060, 0.367, 0.262, 0.035),
        weapon_lock=Box(0.857, 0.353, 0.0955, 0.055),
    ),
    "16:10": Layout(
        card=Box(0.6807, 0.0989, 0.2573, 0.8022),
        title=Box(0, 0, 1, 0.06),
        main=Box(0.0405, 0.1477, 0.55, 0.0416),
        body=Box(0, 0.06, 1, 0.60),
        level=Box(0.0506, 0.3197, 0.1417, 0.0347),
        lock=Box(0.75, 0.309, 0.0955, 0.0495),
        owner=Box(0.15, 0.943, 0.85, 0.057),
        refinement=Box(0.057, 0.364, 0.075, 0.034),
        weapon_level=Box(0.060, 0.320, 0.262, 0.033),
        weapon_lock=Box(0.857, 0.309, 0.0955, 0.0495),
    ),
}


ITEM_COUNT = Box(1530 / 1920, 25 / 1080, 275 / 1920, 45 / 1080)  # 'Artifacts 444/2700'
ARTIFACT_TAB = (448 / 1280, 31 / 720)
WEAPON_TAB = (385 / 1280, 35 / 720)


def detect(width: int, height: int) -> Layout:
    ratio = width / height
    for name, expected in (("16:9", 16 / 9), ("16:10", 16 / 10)):
        if abs(ratio - expected) < 0.02:
            return LAYOUTS[name]
    raise ValueError(f"Unsupported window size {width}x{height}: use a 16:9 or 16:10 resolution")
