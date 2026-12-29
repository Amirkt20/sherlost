"""Signed notes. A session travels with every request, so no copy of the app has to remember who is signed in."""
from __future__ import annotations

import time
from dataclasses import dataclass
from uuid import UUID

import jwt

COOKIE = "sherlost"
DAYS = 30


@dataclass(frozen=True)
class Session:
    person: UUID
    era: int
    since: int


class Passport:
    def __init__(self, secret: str):
        self.secret = secret

    def write(self, person: UUID, era: int) -> str:
        return self.note("session", DAYS * 86_400, sub=str(person), era=era)

    def read(self, token: str) -> Session | None:
        try:
            c = self.read_note(token, "session")
            return Session(UUID(c["sub"]), c["era"], c["iat"]) if c else None
        except (ValueError, KeyError):
            return None

    def note(self, purpose: str, seconds: int, **facts) -> str:
        """The purpose is part of the signature: a link for confirming an address can never be used to sign in."""
        now = int(time.time())
        return jwt.encode({"iss": "sherlost", "aud": purpose, "iat": now, "exp": now + seconds, **facts}, self.secret, "HS256")

    def read_note(self, token: str, purpose: str) -> dict | None:
        try:
            return jwt.decode(token, self.secret, algorithms=["HS256"], issuer="sherlost", audience=purpose, options={"require": ["exp", "iat", "aud"]})
        except jwt.PyJWTError:
            return None
