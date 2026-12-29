"""Turning a photo or a sentence into a direction in the same 512-dimensional space."""
from __future__ import annotations

import gzip
import html
import re
from functools import lru_cache

import numpy as np
import onnxruntime as ort
from PIL import Image

MEAN = np.float32([0.48145466, 0.4578275, 0.40821073])
STD = np.float32([0.26862954, 0.26130258, 0.27577711])


class Clip:
    def __init__(self, folder: str, options: ort.SessionOptions):
        cpu = ["CPUExecutionProvider"]
        self.photo = ort.InferenceSession(f"{folder}/photo.onnx", options, providers=cpu)
        self.text = ort.InferenceSession(f"{folder}/text.onnx", options, providers=cpu)
        self.tokens = Tokens(f"{folder}/bpe.txt.gz")

    def look(self, square: Image.Image) -> np.ndarray:
        """The same object lies on the table in any direction, so four quarter turns are averaged."""
        return unit(self.turns(square).mean(0))

    def turns(self, square: Image.Image) -> np.ndarray:
        image = np.asarray(square.resize((224, 224), Image.BICUBIC), np.float32) / 255
        image = (image - MEAN) / STD
        turns = np.stack([np.rot90(image, k) for k in range(4)]).transpose(0, 3, 1, 2)
        return self.photo.run(None, {"photo": np.ascontiguousarray(turns)})[0]

    def read(self, sentences: list[str]) -> np.ndarray:
        return self.text.run(None, {"tokens": np.stack([self.tokens(s) for s in sentences])})[0]


def unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


class Tokens:
    """CLIP's byte-pair tokenizer."""

    WORDS = re.compile(r"'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|(?:[^\s\w]|_)+", re.IGNORECASE)

    def __init__(self, path: str):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            merges = [tuple(line.split()) for line in f.read().split("\n")[1 : 49152 - 256 - 2 + 1]]
        shown = [*range(ord("!"), ord("~") + 1), *range(ord("¡"), ord("¬") + 1), *range(ord("®"), ord("ÿ") + 1)]
        hidden = [b for b in range(256) if b not in shown]
        self.byte = {b: chr(b) for b in shown} | {b: chr(256 + i) for i, b in enumerate(hidden)}
        letters = [chr(b) for b in shown] + [chr(256 + i) for i in range(len(hidden))]
        vocabulary = letters + [c + "</w>" for c in letters] + ["".join(m) for m in merges]
        self.id = {token: i for i, token in enumerate(vocabulary)}
        self.rank = {pair: i for i, pair in enumerate(merges)}
        self.start, self.end = len(vocabulary), len(vocabulary) + 1
        self.split = lru_cache(20_000)(self._split)

    def __call__(self, sentence: str) -> np.ndarray:
        clean = " ".join(html.unescape(sentence).lower().split())
        ids = [i for word in self.WORDS.findall(clean) for i in self.split(word)][:75]
        out = np.zeros(77, np.int64)
        out[: len(ids) + 2] = [self.start, *ids, self.end]
        return out

    def _split(self, word: str) -> tuple[int, ...]:
        parts = [self.byte[b] for b in word.encode("utf-8")]
        parts[-1] += "</w>"
        while len(parts) > 1:
            pair = min(zip(parts, parts[1:]), key=lambda p: self.rank.get(p, 1 << 30))
            if pair not in self.rank:
                break
            merged, i = [], 0
            while i < len(parts):
                if tuple(parts[i : i + 2]) == pair:
                    merged.append(parts[i] + parts[i + 1])
                    i += 2
                else:
                    merged.append(parts[i])
                    i += 1
            parts = merged
        return tuple(self.id[p] for p in parts)
