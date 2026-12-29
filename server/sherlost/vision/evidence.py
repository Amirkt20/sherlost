"""The second look: finding the same small details in two photos.

The first look compares one vector per photo and is cheap enough for a million things. This one compares
the photos point by point. It is about a hundred times slower, so it only ever sees the best few.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import onnxruntime as ort

from .photo import bounds, relight

SIDE, MOST_POINTS, PAD = 512, 1024, 0.05


@dataclass(frozen=True)
class Details:
    points: np.ndarray  # pixels in the turned, resized crop
    looks: np.ndarray  # one 128-number description per point
    size: tuple[int, int]  # height, width of that crop
    turn: int
    pad: tuple[float, float]  # margin around the object, as a share of the crop's width and height

    def on_object(self, i: np.ndarray) -> np.ndarray:
        """Point positions as shares of the object's own width and height, the right way up."""
        height, width = self.size
        x, y = self.points[i, 0] / width, self.points[i, 1] / height
        for _ in range(self.turn % 4):  # undo the quarter turns
            x, y = 1 - y, x
        px, py = self.pad
        return np.stack([(x - px) / (1 - 2 * px), (y - py) / (1 - 2 * py)], 1)


class Detective:
    def __init__(self, models: str, options: ort.SessionOptions):
        cpu = ["CPUExecutionProvider"]
        self.find = ort.InferenceSession(f"{models}/details.onnx", options, providers=cpu)
        self.pair = ort.InferenceSession(f"{models}/pairs.onnx", options, providers=cpu)

    def details(self, rgb: np.ndarray, alpha: np.ndarray, turn=0) -> Details:
        x0, y0, x1, y1 = bounds(alpha)
        margin = int(PAD * max(x1 - x0, y1 - y0))
        frame = (margin, margin, margin, margin, cv2.BORDER_REPLICATE)
        crop = cv2.copyMakeBorder(relight(rgb, alpha)[y0:y1, x0:x1], *frame)
        mask = cv2.copyMakeBorder(alpha[y0:y1, x0:x1], *frame[:4], cv2.BORDER_CONSTANT, value=0)
        scale = SIDE / max(crop.shape[:2])
        width, height = (max(16, round(v * scale / 16) * 16) for v in (crop.shape[1], crop.shape[0]))
        crop = cv2.resize(crop, (width, height), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
        mask = cv2.erode((cv2.resize(mask, (width, height)) > 160).astype(np.uint8), np.ones((9, 9), np.uint8))
        crop, mask = np.ascontiguousarray(np.rot90(crop, turn)), np.rot90(mask, turn)

        points, sure, looks = self.find.run(None, {"image": (crop.astype(np.float32) / 255).transpose(2, 0, 1)[None]})
        points, sure, looks = points[0], sure[0], looks.reshape(-1, 128)
        inside = mask[points[:, 1].astype(int), points[:, 0].astype(int)] > 0
        best = np.flatnonzero(inside)[np.argsort(-sure[inside])[:MOST_POINTS]]
        pad = (margin / (x1 - x0 + 2 * margin), margin / (y1 - y0 + 2 * margin))
        return Details(points[best].astype(np.float32), looks[best].astype(np.float32), crop.shape[:2], turn, pad)

    def compare(self, one: Details, two: Details) -> list[list[float]]:
        """Details that appear in both photos in the same arrangement: [x, y, x, y] on the two objects."""
        if min(len(one.points), len(two.points)) < 8:
            return []
        found, sure = self.pair.run(None, {
            "kpts0": centred(one), "kpts1": centred(two), "desc0": one.looks[None], "desc1": two.looks[None],
        })
        found = found[sure > 0.3]
        if len(found) < 8:
            return []
        try:
            _, keep = cv2.findFundamentalMat(one.points[found[:, 0]], two.points[found[:, 1]], cv2.USAC_MAGSAC, 4.0, 0.999, 5000)
        except cv2.error:  # the points lie on one line, so they prove nothing
            return []
        if keep is None:
            return []
        found = found[keep.ravel() > 0]
        return np.concatenate([one.on_object(found[:, 0]), two.on_object(found[:, 1])], 1).round(4).tolist()


def centred(d: Details) -> np.ndarray:
    height, width = d.size
    return ((d.points - np.float32([width, height]) / 2) / (max(d.size) / 2))[None].astype(np.float32)
