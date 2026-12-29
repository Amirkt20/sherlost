"""Identifiers that any copy of the app can hand out on its own, without asking the others."""
from __future__ import annotations

import secrets
import time
from datetime import UTC, datetime
from uuid import UUID

LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L or U, so a tag can be read out loud


def new_id(at: datetime | None = None) -> UUID:
    """UUID version 7: it starts with the time, so new rows sort last and belong to one month."""
    ms = int((at.timestamp() if at else time.time()) * 1000)
    rand = secrets.randbits(74)
    return UUID(int=ms << 80 | 7 << 76 | (rand >> 62) << 64 | 2 << 62 | rand & (1 << 62) - 1)


def first_id(at: datetime) -> UUID:
    """The smallest id of that moment. Months are cut at these ids."""
    return UUID(int=int(at.timestamp() * 1000) << 80)


def born(id: UUID) -> datetime:
    return datetime.fromtimestamp((id.int >> 80) / 1000, UTC)


def tag(id: UUID) -> str:
    """The short number on the label, such as K7F3Q."""
    n, out = id.int & (1 << 62) - 1, ""
    for _ in range(5):
        n, r = divmod(n, len(LETTERS))
        out += LETTERS[r]
    return out


def pickup_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"
