"""How well does Sherlost recognise things? Takes photos of the same thing, hides them among many others, and looks for them.

    python tools/bench.py                                the demo photos only
    python tools/bench.py --others some/folder           with every photo in that folder as a wrong answer
    python tools/bench.py --things folder --skip dog cat  your own things: one folder for each thing, with two or more photos in it
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "server"))

from sherlost.core.rules import STRONG_DETAILS  # noqa: E402
from sherlost.vision import Eyes  # noqa: E402
from sherlost.vision.photo import NotAPhoto, open_photo  # noqa: E402

KINDS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}


def things_in(a) -> dict[str, list[Path]]:
    if a.things:
        folders = [f for f in sorted(a.things.iterdir()) if f.is_dir() and not any(f.name.startswith(s) for s in a.skip)]
        found = {f.name: sorted(p for p in f.iterdir() if p.suffix.lower() in KINDS) for f in folders}
    else:
        found = {f.stem: [f, ROOT / "demo" / "lost" / f.name] for f in sorted((ROOT / "demo" / "found").glob("*.jpg"))}
    return {name: photos for name, photos in found.items() if len(photos) > 1}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--things", type=Path)
    p.add_argument("--skip", nargs="*", default=[], help="folders of --things that start with these words")
    p.add_argument("--others", type=Path)
    p.add_argument("--models", default=os.getenv("MODELS_DIR", str(ROOT / "models")))
    a = p.parse_args()
    eyes = Eyes(a.models, threads=os.cpu_count() or 2)

    things = things_in(a)
    paths = [path for photos in things.values() for path in photos]
    owner = np.array([n for n, photos in enumerate(things.values()) for _ in photos])
    start = time.time()
    mine = np.stack([eyes.see(open_photo(path.read_bytes()), read=False).vector for path in paths])
    print(f"{len(things)} things, {len(paths)} photos, {(time.time() - start) / len(paths):.2f} seconds for each first look without reading")

    others, other_paths = [], []
    for f in sorted(a.others.rglob("*")) if a.others else []:
        if f.suffix.lower() in KINDS:
            try:
                others.append(eyes.see(open_photo(f.read_bytes()), read=False).vector)
            except NotAPhoto:
                continue
            other_paths.append(f)
            if len(others) % 500 == 0:
                print(f"  {len(others)} other photos", flush=True)

    # Every photo is once "lost", and each other photo of the same thing is once the only right one on the shelf.
    alike = mine @ mine.T
    far = mine @ np.stack(others).T if others else np.zeros((len(mine), 0), "f4")
    pairs = [(i, j) for i in range(len(paths)) for j in range(len(paths)) if i != j and owner[i] == owner[j]]
    wrong = [np.concatenate([alike[i][owner != owner[i]], far[i]]) for i in range(len(paths))]
    truth = np.array([alike[i, j] for i, j in pairs])
    lose = np.random.default_rng(1)
    for size in [n for n in (10, 100, 500, 1000, 2000) if n < len(wrong[0])] + [len(wrong[0])]:
        above = np.array([(lose.choice(wrong[i], size, replace=False) > t).sum() for (i, _), t in zip(pairs, truth)])
        print(f"among {size} others: right one in first place {100 * (above == 0).mean():.1f}%, in the first three {100 * (above < 3).mean():.1f}% of {len(pairs)} searches")
    missed = {}
    for (i, _), t in zip(pairs, truth):
        if (wrong[i] > t).any():
            missed[list(things)[owner[i]]] = missed.get(list(things)[owner[i]], 0) + 1
    print("searches where something else came first:", missed or "none")
    every = np.concatenate(wrong)
    print(f"how alike: the same thing {truth.min():.2f} to {truth.max():.2f}, half of them above {np.median(truth):.2f}; "
          f"99% of other things below {np.percentile(every, 99):.2f}, at most {every.max():.2f}")

    shown = {}

    def exhibit(path: Path):
        if path not in shown:
            shown[path] = eyes.exhibit(open_photo(path.read_bytes()))
        return shown[path]

    same = sorted((len(eyes.evidence(exhibit(paths[i]), exhibit(paths[j]))) for i, j in pairs if i < j), reverse=True)
    closest = [(paths + other_paths)[int(np.argmax(np.concatenate([np.where(owner == owner[i], -1, alike[i]), far[i]])))] for i in range(len(paths))]
    different = sorted((len(eyes.evidence(exhibit(path), exhibit(close))) for path, close in zip(paths, closest)), reverse=True)
    print(f"second look: the same thing shares {STRONG_DETAILS} details or more in {100 * np.mean(np.array(same) >= STRONG_DETAILS):.0f}% of {len(same)} pairs, at most {same[0]}")
    print(f"second look at the most similar wrong thing: at most {different[:5]} shared details in {len(different)} pairs")


if __name__ == "__main__":
    main()
