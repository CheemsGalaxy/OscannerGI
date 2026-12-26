"""RapidOCR wrapper. Images are BGR numpy arrays."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Line:
    text: str
    y: float  # vertical centre, 0-1 of the image
    x: float  # left edge, 0-1 of the image
    score: float = 1.0


def _join_rows(lines: list[Line], tolerance: float) -> list[Line]:
    """Merge pieces of one visual row that were detected separately."""
    rows: list[list[Line]] = []
    for line in sorted(lines, key=lambda item: item.y):
        if rows and line.y - rows[-1][-1].y < tolerance:
            rows[-1].append(line)
        else:
            rows.append([line])
    joined = []
    for row in rows:
        row.sort(key=lambda item: item.x)
        joined.append(Line(" ".join(p.text for p in row), sum(p.y for p in row) / len(row),
                           row[0].x, min(p.score for p in row)))
    return joined


def _trim(image: np.ndarray) -> np.ndarray:
    """Cut a one-row crop down to its text: loose margins make the model misread small text."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(int)
    rows, columns = np.where(np.abs(gray - np.median(gray)) > 60)
    if not len(rows):
        return image
    top, bottom, left, right = rows.min(), rows.max(), columns.min(), columns.max()
    pad = max(2, (bottom - top) // 4)
    return image[max(0, top - pad):bottom + pad + 1, max(0, left - 2 * pad):right + 2 * pad + 1]


class Ocr:
    """One engine per worker thread: three single-threaded engines beat one using every core."""
    WIDTH = 448  # cards are scaled to this so every resolution looks alike to the model

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR  # slow import, only when needed
        self._engine = RapidOCR(det_limit_type="max", det_limit_side_len=960, rec_batch_num=1,
                                intra_op_num_threads=1, inter_op_num_threads=1)

    def lines(self, image: np.ndarray) -> list[Line]:
        """Find and read all text rows, top to bottom."""
        factor = self.WIDTH / image.shape[1]
        mode = cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC
        image = cv2.resize(image, None, fx=factor, fy=factor, interpolation=mode)
        height, width = image.shape[:2]
        result, _ = self._engine(image, use_det=True, use_cls=False, use_rec=True)
        found = [Line(text, float(np.mean([p[1] for p in box])) / height,
                      min(p[0] for p in box) / width, float(score))
                 for box, text, score in result or ()]
        return _join_rows(found, tolerance=9 / height)

    def single(self, image: np.ndarray) -> str:
        """Read a crop that holds exactly one row of text. Much faster than lines()."""
        image = _trim(image)
        factor = 48 / image.shape[0]
        mode = cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC
        image = cv2.resize(image, None, fx=factor, fy=factor, interpolation=mode)
        result, _ = self._engine(image, use_det=False, use_cls=False, use_rec=True)
        return " ".join(row[0] for row in result or ()).strip()
