"""The decisions. Plain functions without a database or a network, so each can be tested on its own."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from .things import Org, Verdict

STRONG_DETAILS = 30  # shared details. In the tests, different things never had more than 23


@dataclass(frozen=True)
class Clues:
    look: float  # how alike the two photos are, or the photo and the description
    by_text: bool  # the owner described it in words instead of a photo
    details: int | None = None  # small details found in both photos; None when nobody compared them
    shared_words: int = 0  # printed words that both photos show
    same_kind: bool | None = None
    same_colour: bool | None = None
    too_early: bool = False  # it was found before the owner says it was lost


def certainty(c: Clues) -> float:
    """0 to 1. The numbers come from tools/bench.py, see docs/matching.md."""
    if c.by_text:
        score = (c.look - 0.29) * 40
    else:
        score = (c.look - 0.80) * 24
        if c.details is not None and c.details >= STRONG_DETAILS:
            score += 2.5 + min(c.details, 150) / 60
    score += 1.6 * min(c.shared_words, 2)
    score += {True: 0.4, False: -0.8, None: 0}[c.same_kind]
    score += {True: 0.3, False: -0.5, None: 0}[c.same_colour]
    # A description fits many things, and a wrong time may be a mistake or a sign of a different thing.
    # Either way the match may be shown, but it is never certain.
    most = 0.50 if c.too_early else 0.60 if c.by_text else 0.99
    return min(1 / (1 + math.exp(-score)), most)


def verdict(sure: float, org: Org) -> Verdict:
    if sure >= org.tell_from:
        return Verdict.TELL
    return Verdict.ASK if sure >= org.show_from else Verdict.DROP


def could_be(lost_at: datetime, found_at: datetime) -> bool:
    """Nobody finds a thing before it is lost. People misremember, so half a day of slack."""
    return found_at >= lost_at - timedelta(hours=12)


def readable(text: str) -> bool:
    """The text model learned English. Other alphabets would give a confident but random answer."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() or "\u00c0" <= c <= "\u024f" for c in letters) > 0.7 * len(letters)


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def alike(a: str, b: str) -> bool:
    a, b = plain(a), plain(b)
    if min(len(a), len(b)) < 3:
        return a == b and a != ""
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return True
    return goes_on(a, b) or goes_on(b, a) or SequenceMatcher(None, a, b).ratio() >= 0.8


def goes_on(a: str, b: str) -> bool:
    """On something round each photo shows another part: "Riverside Unive" goes on as "ide University"."""
    return any(a.endswith(b[:n]) for n in range(6, min(len(a), len(b))))


def shared(one: list[str], two: list[str]) -> list[str]:
    """Words that both photos show. Reading makes small mistakes, so TRiSTAR and TRISTAR are the same."""
    return [w for w in one if any(alike(w, v) for v in two)]


def secret(words: list[str]) -> list[str]:
    """Printed words that only the owner is likely to know."""
    return [w for w in words if len(plain(w)) >= 3 and not plain(w).isdigit()]


def question(words: list[str]) -> str:
    if secret(words):
        return "What is printed on it? We blurred the words in the picture."
    return "Name one detail that the picture does not show, such as a scratch or what is inside."


def answer_fits(answer: str, words: list[str]) -> bool | None:
    """True or False when the photo can settle it, None when a person has to look."""
    hidden = secret(words)
    if not hidden:
        return None
    given = [answer, *re.findall(r"\w+", answer)]
    return any(alike(g, w) for g in given if len(plain(g)) >= 3 for w in hidden)


def needs_desk(sure: float, fits: bool | None, shown: int, org: Org) -> bool:
    """People only look at the exceptions.

    `shown` is how many of the printed words can be read in the owner's own photo. Somebody could save the picture
    from the shelf and send it back as "my photo", but in that picture the words are blurred.
    """
    return not (org.self_service and sure >= org.tell_from and fits is True and shown > 0)
