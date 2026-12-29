"""Reading what is printed on the object, whichever way up it lies."""
from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR


@dataclass(frozen=True)
class Word:
    text: str
    sure: float
    box: tuple[tuple[float, float], ...]  # corners, as a share of the photo's width and height


class Reader:
    def __init__(self, threads: int):
        self.ocr = RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1)

    def __call__(self, rgb: np.ndarray, alpha: np.ndarray) -> list[Word]:
        """Looks for words in the photo as it lies and after a quarter turn, and reads each of them both ways up.

        The direction with the most sensible text counts. The others only add clear words in places that are still empty,
        because every word has to be hidden in the public picture, also a small one on the side.
        """
        scale = min(1.0, 960 / max(rgb.shape[:2]))
        small = cv2.cvtColor(cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR)
        directions = []
        for turned in (False, True):
            view = cv2.rotate(small, cv2.ROTATE_90_CLOCKWISE) if turned else small
            boxes, _ = self.ocr.text_detector(view)
            if boxes is None or not len(boxes):
                continue
            boxes = self.ocr.sorted_boxes(boxes)
            pieces = self.ocr.get_crop_img_list(view, boxes)
            for upside_down in (False, True):
                read, _ = self.ocr.text_recognizer([cv2.rotate(p, cv2.ROTATE_180) if upside_down else p for p in pieces])
                words = [self._word(box, text, sure, turned, small.shape[:2]) for box, (text, sure) in zip(boxes, read)]
                words = [w for w in words if believable(w) and on_object(w, alpha)]
                score = sum(len(plain(w.text)) * w.sure for w in words)
                if turned or upside_down:  # a stripe or a hole easily looks like a letter in one of the other directions
                    score = score / 1.15 if score > 3 else 0
                directions.append((score, words[::-1] if upside_down else words))
        directions.sort(key=lambda d: -d[0])
        best = directions[0][1] if directions and directions[0][0] else []
        for _, words in directions:
            best = best + [w for w in words if w.sure > 0.8 and len(plain(w.text)) >= 3 and not any(touch(w, b) for b in best)]
        return best

    @staticmethod
    def _word(corners, text, sure, turned, shape) -> Word:
        height, width = shape
        points = [(y, height - x) if turned else (x, y) for x, y in corners]
        return Word(text.strip(), float(sure), tuple((round(float(x) / width, 4), round(float(y) / height, 4)) for x, y in points))


def believable(word: Word) -> bool:
    letters = len(plain(word.text))
    return letters > 2 and word.sure > 0.6 or letters == 2 and word.sure > 0.75


def touch(one: Word, two: Word) -> bool:
    a, b = np.array(one.box), np.array(two.box)
    return bool((a.min(0) < b.max(0)).all() and (b.min(0) < a.max(0)).all())


def on_object(word: Word, alpha: np.ndarray) -> bool:
    x, y = np.mean(word.box, axis=0)
    height, width = alpha.shape
    return alpha[min(height - 1, int(y * height)), min(width - 1, int(x * width))] > 110


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())
