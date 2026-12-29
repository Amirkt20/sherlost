"""Opening uploads safely and preparing an object for the models."""
from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()  # iPhone photos arrive as HEIC when they come from a Mac
Image.MAX_IMAGE_PIXELS = 80_000_000

LONG_SIDE = 1600
GREY = (127, 127, 127)


class NotAPhoto(ValueError):
    pass


def open_photo(data: bytes) -> Image.Image:
    """Decode, turn upright and shrink. Re-encoding later drops EXIF, so GPS positions are never stored."""
    try:
        image = Image.open(io.BytesIO(data))
        image.draft("RGB", (LONG_SIDE, LONG_SIDE))
        image = ImageOps.exif_transpose(image)
        if image.has_transparency_data:  # a cut-out picture: give it a plain background
            image = Image.alpha_composite(Image.new("RGBA", image.size, (*GREY, 255)), image.convert("RGBA"))
        image = image.convert("RGB")
    except Exception as error:
        raise NotAPhoto(str(error)) from error
    if min(image.size) < 64:
        raise NotAPhoto("the photo is smaller than 64 pixels")
    image.thumbnail((LONG_SIDE, LONG_SIDE), Image.LANCZOS)
    return image


def to_jpeg(image: Image.Image, quality=86) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def to_webp(image: Image.Image, long_side=720, quality=82) -> bytes:
    image = image.copy()
    image.thumbnail((long_side, long_side), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "WEBP", quality=quality, method=4)
    return out.getvalue()


def relight(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Bring a dark or washed-out object to a normal brightness, so the hour of the day does not matter."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    inside = lab[..., 0][alpha > 110]
    if inside.size:
        level = np.clip(np.percentile(inside, 70) / 255, 0.02, 0.98)
        gamma = float(np.clip(np.log(0.6) / np.log(level), 0.4, 1.15))
        lab[..., 0] = cv2.LUT(lab[..., 0], (255 * (np.arange(256) / 255.0) ** gamma).astype(np.uint8))
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)


def bounds(alpha: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.where(alpha > 110)
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def square_on_grey(rgb: np.ndarray, alpha: np.ndarray, pad=0.08) -> Image.Image:
    """The object alone, centred on plain grey: the table it was lying on must not count as a clue."""
    x0, y0, x1, y1 = bounds(alpha)
    a = (alpha[y0:y1, x0:x1, None] / 255).astype(np.float32)
    flat = (rgb[y0:y1, x0:x1] * a + np.float32(GREY) * (1 - a)).astype(np.uint8)
    side = int(max(flat.shape[:2]) * (1 + 2 * pad))
    canvas = Image.new("RGB", (side, side), GREY)
    canvas.paste(Image.fromarray(flat), ((side - flat.shape[1]) // 2, (side - flat.shape[0]) // 2))
    return canvas
