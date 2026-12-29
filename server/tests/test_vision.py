"""The real models on the demo photos. Skipped where the models were not built (tools/build_models.py)."""
import io
import os
from pathlib import Path

import numpy as np
import pytest

from sherlost.core.rules import STRONG_DETAILS, alike

ROOT = Path(__file__).parents[2]
MODELS = Path(os.getenv("MODELS_DIR", ROOT / "models"))
FOUND = sorted((ROOT / "demo" / "found").glob("*.jpg"))
pytestmark = pytest.mark.skipif(not (MODELS / "photo.onnx").exists() or not FOUND, reason="no models or no demo photos")


@pytest.fixture(scope="module")
def eyes():
    from sherlost.vision import Eyes
    return Eyes(str(MODELS))


@pytest.fixture(scope="module")
def seen(eyes):
    from sherlost.vision.photo import open_photo
    photos = {(side, f.stem): open_photo((ROOT / "demo" / side / f.name).read_bytes()) for side in ("found", "lost") for f in FOUND}
    return {key: (photo, eyes.see(photo)) for key, photo in photos.items()}


def test_every_lost_photo_finds_its_own_thing(seen):
    names = [f.stem for f in FOUND]
    found = np.stack([seen["found", n][1].vector for n in names])
    for n in names:
        assert names[int((found @ seen["lost", n][1].vector).argmax())] == n


def test_the_room_is_left_out(seen):
    for photo, sight in seen.values():
        corners = [sight.alpha[y, x] for y in (3, -4) for x in (3, -4)]
        assert 0.01 < (sight.alpha > 110).mean() < 0.95 and sum(c < 110 for c in corners) >= 2


def has(words, word):
    return any(alike(word, w) for w in words)  # one wrong letter is fine, because the app compares words like this too


def test_it_reads_words_in_any_direction(eyes, seen):
    assert has(seen["found", "blue-backpack"][1].text, "jansport") and has(seen["found", "alarm-clock"][1].text, "crosley")
    for turn in (90, 180, 270):  # a phone does not care how you hold it
        assert has(eyes.see(seen["found", "blue-backpack"][0].rotate(turn, expand=True)).text, "jansport"), turn


def test_words_are_really_gone_from_the_public_picture(eyes, seen):
    photo, sight = seen["found", "blue-backpack"]
    public = eyes.cut(photo, sight, hide_words=True).convert("RGB")
    again = eyes.reader(np.asarray(public), np.full(public.size[::-1], 255, np.uint8))
    assert not has([w.text for w in again], "jansport")


def test_the_second_look_tells_same_from_different(eyes, seen):
    show = lambda side, name: eyes.exhibit(seen[side, name][0])
    assert len(eyes.evidence(show("lost", "blue-backpack"), show("found", "blue-backpack"))) >= STRONG_DETAILS
    assert len(eyes.evidence(show("lost", "blue-backpack"), show("found", "red-backpack"))) < STRONG_DETAILS


def test_words_find_things(eyes, seen):
    names = [f.stem for f in FOUND]
    found = np.stack([seen["found", n][1].vector for n in names])
    for say, name in (("a teddy bear", "teddy-bear"), ("red rubber boots", "red-boot"), ("grey gloves", "grey-gloves"), ("lunch box with dinosaurs", "dinosaur-lunch-box")):
        assert names[int((found @ eyes.understand(say)).argmax())] == name


def test_photos_from_an_iphone_open_and_lose_their_position():
    import pillow_heif
    from PIL import Image

    from sherlost.vision.photo import NotAPhoto, open_photo, to_jpeg
    exif = Image.Exif()
    exif[0x0112] = 6  # lies on its side
    exif.get_ifd(0x8825)[1] = "N"  # a GPS position
    jpeg, heic = io.BytesIO(), io.BytesIO()
    picture = Image.fromarray(np.random.default_rng(1).integers(0, 255, (300, 400, 3), np.uint8))
    picture.save(jpeg, "JPEG", exif=exif)
    pillow_heif.from_pillow(picture).save(heic)
    upright = open_photo(jpeg.getvalue())
    assert upright.size == (300, 400)
    assert not Image.open(io.BytesIO(to_jpeg(upright))).getexif()
    assert open_photo(heic.getvalue()).size == (400, 300)
    for bad in (b"", b"not a photo at all" * 20, jpeg.getvalue()[:400]):
        with pytest.raises(NotAPhoto):
            open_photo(bad)
