"""Everything the system can tell from one photo."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from ..core.kinds import KINDS, PRIVATE, RISKY
from .clip import Clip, unit
from .cutout import Cutout, clean_edge
from .evidence import Details, Detective
from .looks import colours
from .photo import bounds, relight, square_on_grey
from .words import Reader, Word

STRONG = 25  # shared details that different objects never reached in the tests: their most was 16
ASK = ("a photo of {}", "{} on a plain grey background", "a close-up photo of {}")


@dataclass(frozen=True)
class Sight:
    vector: np.ndarray
    kind: str
    kind_sure: float
    private: bool  # may be a key, a card or medicine: do not show the photo to others
    colours: list[str]
    words: list[Word]
    alpha: np.ndarray

    @property
    def text(self) -> list[str]:
        return [w.text for w in self.words]


class Eyes:
    def __init__(self, models: str = "models", threads: int = 2):
        options = ort.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        options.enable_cpu_mem_arena = False  # 0.7 GB per worker instead of 2.3, at the same speed
        cv2.setNumThreads(threads)
        self.cutout = Cutout(f"{models}/cutout.onnx", options)
        self.clip = Clip(models, options)
        self.reader = Reader(threads)
        self.detective = Detective(models, options)
        described = [(kind, words) for kind, several in KINDS.items() for words in several]
        asked = self.clip.read([a.format(words) for _, words in described for a in ASK])
        self.kind_names = [kind for kind, _ in described]
        self.kind_vectors = unit(asked.reshape(len(described), len(ASK), -1).mean(1))

    def see(self, photo: Image.Image, read=True) -> Sight:
        rgb = np.asarray(photo)
        alpha = self.cutout(rgb)
        lit = relight(rgb, alpha)
        vector = self.clip.look(square_on_grey(lit, alpha))
        kind, sure, private = self.name(vector)
        words = self.reader(lit, alpha) if read else []
        return Sight(vector, kind, sure, private, colours(rgb, alpha), words, alpha)

    def name(self, vector: np.ndarray) -> tuple[str, float, bool]:
        chance = np.exp(100 * (self.kind_vectors @ vector))
        total: dict[str, float] = {}
        for kind, c in zip(self.kind_names, chance / chance.sum()):
            total[kind] = total.get(kind, 0.0) + float(c)
        best = max(total, key=total.get)
        return best, total[best], best in PRIVATE or sum(total[k] for k in RISKY) > 0.2

    def understand(self, sentence: str) -> np.ndarray:
        return unit(self.clip.read([sentence, f"a photo of {sentence}"]).mean(0))

    def cut(self, photo: Image.Image, sight: Sight, hide_words=False) -> Image.Image:
        """The object on a transparent background, so nobody sees the room. Printed words can be blurred."""
        rgb = np.array(photo)
        if hide_words:
            for word in sight.words:
                blur(rgb, word.box)
        return Image.fromarray(np.dstack([rgb, clean_edge(sight.alpha)])).crop(bounds(sight.alpha))

    def evidence(self, one: Exhibit, two: Exhibit) -> list[list[float]]:
        """Details that both photos share. The second photo is first turned the way the first one lies."""
        best: list[list[float]] = []
        for turn in np.argsort(-(two.turns @ one.turns[0]))[:2]:
            found = self.detective.compare(self._details(one, 0), self._details(two, int(turn)))
            best = max(best, found, key=len)
            if len(best) >= STRONG:
                break
        return best

    def exhibit(self, photo: Image.Image) -> Exhibit:
        rgb = np.asarray(photo)
        alpha = self.cutout(rgb)
        return Exhibit(rgb, alpha, self.clip.turns(square_on_grey(relight(rgb, alpha), alpha)), {})

    def _details(self, exhibit: Exhibit, turn: int) -> Details:
        if turn not in exhibit.details:
            exhibit.details[turn] = self.detective.details(exhibit.rgb, exhibit.alpha, turn)
        return exhibit.details[turn]


def blur(rgb: np.ndarray, box) -> None:
    """Replaces a word by a few flat blocks. Unlike a soft blur, that cannot be calculated back."""
    height, width = rgb.shape[:2]
    points = np.float32(box) * (width, height)
    grow = 0.25 * min(np.linalg.norm(points[0] - points[3]), np.linalg.norm(points[0] - points[1]))
    x0, y0 = np.maximum(points.min(0) - grow, 0).astype(int)
    x1, y1 = np.minimum(points.max(0) + grow, (width, height)).astype(int)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    patch = rgb[y0:y1, x0:x1]
    side = max(1, int(min(patch.shape[:2]) / 1.6))
    few = cv2.resize(patch, (max(1, round(patch.shape[1] / side)), max(1, round(patch.shape[0] / side))), interpolation=cv2.INTER_AREA)
    rgb[y0:y1, x0:x1] = cv2.GaussianBlur(cv2.resize(few, (patch.shape[1], patch.shape[0]), interpolation=cv2.INTER_LINEAR), (0, 0), side / 3)


@dataclass(frozen=True)
class Exhibit:
    """A photo prepared for the second look. It remembers its details, so each is worked out once."""

    rgb: np.ndarray
    alpha: np.ndarray
    turns: np.ndarray
    details: dict[int, Details]
