"""Which colours a thing has, in the words people use for them."""
from __future__ import annotations

import cv2
import numpy as np


def colours(rgb: np.ndarray, alpha: np.ndarray, most=2) -> list[str]:
    """The names a person would use. A coloured label counts for more than the grey around it."""
    small = cv2.resize(rgb, (160, 160), interpolation=cv2.INTER_AREA)
    inside = cv2.resize(alpha, (160, 160), interpolation=cv2.INTER_AREA) > 200
    pixels = cv2.cvtColor(small, cv2.COLOR_RGB2LAB)[inside].astype(np.float32)
    if len(pixels) < 50:
        return []
    cv2.setRNGSeed(7)
    _, label, centre = cv2.kmeans(pixels, min(6, len(pixels)), None, (3, 20, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    share = np.bincount(label.ravel(), minlength=len(centre)) / len(pixels)
    total: dict[str, float] = {}
    for (light, a, b), part in zip(centre, share):
        name = colour_name(float(light) / 2.55, float(a) - 128, float(b) - 128)
        strength = 1 if name in ("black", "grey", "white") else 2.2
        total[name] = total.get(name, 0) + float(part) * strength
    ranked = sorted(total.items(), key=lambda kv: -kv[1])
    return [name for name, part in ranked[:most] if part >= 0.2] or [ranked[0][0]]


def colour_name(light: float, a: float, b: float) -> str:
    """From CIELAB: how light it is, how strong the colour is, and its angle on the colour wheel."""
    strength, angle = float(np.hypot(a, b)), float(np.degrees(np.arctan2(b, a)) % 360)
    if light < 22 and strength < 14:
        return "black"
    if strength < 11 or (strength < 17 and 30 < angle < 110):  # warm lamps tint everything a little yellow
        return "black" if light < 30 else "grey" if light < 74 else "white"
    if angle < 20 or angle >= 345:
        return "pink" if light > 58 else "red"
    if angle < 48:
        return "red" if strength > 38 or light < 30 else "brown" if light < 58 else "pink"
    if angle < 76:
        return "brown" if light < 55 else "orange" if strength > 42 else "beige"
    if angle < 108:
        return "brown" if light < 42 else "yellow" if strength > 45 else "beige"
    if angle < 168:
        return "green"
    if angle < 225:
        return "teal"
    if angle < 310:
        return "navy" if light < 30 else "blue"
    return "purple"
