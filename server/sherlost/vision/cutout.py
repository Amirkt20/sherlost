"""Finding the object in the photo and leaving the room behind it out."""
from __future__ import annotations

import cv2
import numpy as np
import onnxruntime as ort

MEAN, STD = np.float32([0.485, 0.456, 0.406]), np.float32([0.229, 0.224, 0.225])


class Cutout:
    def __init__(self, path: str, options: ort.SessionOptions):
        self.net = ort.InferenceSession(path, options, providers=["CPUExecutionProvider"])
        self.input = self.net.get_inputs()[0].name

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        """Returns the object's opacity, 0 to 255, at the size of the photo."""
        small = cv2.resize(rgb, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32)
        small = (small / max(small.max(), 1) - MEAN) / STD
        rough = self.net.run([self.net.get_outputs()[0].name], {self.input: small.transpose(2, 0, 1)[None]})[0][0, 0]
        rough = (rough - rough.min()) / (np.ptp(rough) + 1e-6)

        height, width = rgb.shape[:2]
        rough = cv2.resize(rough, (width, height), interpolation=cv2.INTER_CUBIC)
        guide = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
        fine = follow_edges(guide, rough.astype(np.float32), radius=max(4, max(height, width) // 120))
        alpha = (np.clip((fine - 0.35) / 0.4, 0, 1) * 255).astype(np.uint8)
        alpha = drop_specks(alpha)
        if (alpha > 110).mean() < 0.004:  # nothing stood out, so keep the whole photo
            alpha[:] = 255
        return alpha


def follow_edges(guide: np.ndarray, mask: np.ndarray, radius: int, eps=1e-3) -> np.ndarray:
    """Guided filter (He et al. 2010): snaps the soft 320-pixel mask to the real edges in the photo."""
    size = (2 * radius + 1, 2 * radius + 1)
    mean = lambda x: cv2.blur(x, size)
    mg, mm = mean(guide), mean(mask)
    a = (mean(guide * mask) - mg * mm) / (mean(guide * guide) - mg * mg + eps)
    b = mm - a * mg
    return mean(a) * guide + mean(b)


def clean_edge(alpha: np.ndarray) -> np.ndarray:
    """Only for the eye: takes off the thin hairs that a busy floor leaves along the edge."""
    soft = cv2.GaussianBlur(alpha, (0, 0), max(1.0, max(alpha.shape) / 640)).astype(np.float32) / 255
    return (np.clip((soft - 0.52) / 0.22, 0, 1) * 255).astype(np.uint8)


def drop_specks(alpha: np.ndarray, keep=0.12) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats((alpha > 110).astype(np.uint8), connectivity=8)
    if count <= 2:
        return alpha
    areas = stats[:, cv2.CC_STAT_AREA].copy()
    areas[0] = 0
    wanted = areas >= keep * areas.max()
    pieces = wanted[labels].astype(np.uint8)
    if wanted.sum() >= 3:  # a big pale thing sometimes falls apart: then take everything between the pieces
        hull = cv2.convexHull(np.argwhere(pieces)[:, ::-1].astype(np.int32))
        if areas[wanted].sum() < 0.45 * cv2.contourArea(hull):
            whole = cv2.fillConvexPoly(np.zeros_like(alpha), hull, 255)
            return cv2.GaussianBlur(whole, (0, 0), 2)
    near = cv2.dilate(pieces, np.ones((9, 9), np.uint8))
    return np.where(near > 0, alpha, 0).astype(np.uint8)
