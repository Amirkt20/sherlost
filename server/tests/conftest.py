"""The tests run against a real PostgreSQL, Redis and Qdrant. Only the models and the photo storage are replaced by small stand-ins."""
from __future__ import annotations

import os
import re
import uuid
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
import numpy as np
import pytest

from sherlost.app.letters import Letters
from sherlost.app.seeing import Seeing
from sherlost.core.ids import new_id
from sherlost.core.things import Org, Role
from sherlost.infra.line import MAIL
from sherlost.settings import Settings

PG = os.getenv("TEST_DATABASE_URL", "postgresql://sherlost@localhost:5432")
REDIS = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")
QDRANT = os.getenv("TEST_QDRANT_URL", "http://localhost:6333")


class MemoryPhotos:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    async def open(self): ...
    async def close(self): ...
    async def ready(self): ...

    async def put(self, key, data, kind):
        self.files[key] = data

    async def get(self, key):
        return self.files.get(key)

    async def delete(self, *keys):
        for key in keys:
            self.files.pop(key, None)


class PretendEyes:
    """A photo is a line of text such as 'umbrella|black|ACME': what it shows, its colour and what is printed on it."""

    def understand(self, sentence):
        return self.vector(sentence.split()[-1])

    def name(self, vector):
        return "Umbrella", 1.0, False

    def evidence(self, one: bytes, two: bytes):
        return [[0.1, 0.1, 0.2, 0.2]] * (40 if one == two else 3)

    @staticmethod
    def vector(word):
        v = np.random.default_rng(abs(hash_of(word))).normal(size=512).astype("f4")
        return v / np.linalg.norm(v)


def hash_of(word: str) -> int:
    return uuid.uuid5(uuid.NAMESPACE_OID, word).int % 2**32


def another_photo(vector, seed: int):
    """Real photos of one thing are never exactly equal: about 0.93 alike."""
    noise = np.random.default_rng(seed).normal(size=512).astype("f4")
    mixed = vector + 0.275 * noise / np.linalg.norm(noise)
    return mixed / np.linalg.norm(mixed)


class PretendSeeing(Seeing):
    shots = 0

    def _exhibit(self, raw: bytes):
        return raw

    def _look(self, raw: bytes):
        from types import SimpleNamespace

        from sherlost.vision.photo import NotAPhoto

        try:
            thing, colour, words = raw.decode().split("|")[:3]
        except (UnicodeDecodeError, ValueError):
            raise NotAPhoto("not a photo") from None
        thing = thing.strip()
        self.shots += 1
        vector = another_photo(PretendEyes.vector(thing), self.shots)
        sight = SimpleNamespace(vector=vector, kind=thing.capitalize(), colours=[colour], text=[w for w in words.split(",") if w], private=thing == "keys")
        return {"photo": raw, "cut": b"cut", "blurred": b"blurred", "size": [100, 100], "sight": sight}


def picture(thing: str, colour="black", words="") -> bytes:
    return f"{thing}|{colour}|{words}|".ljust(120).encode()


class PretendPost:
    on = True

    def __init__(self):
        self.sent = []

    async def send(self, to, subject, text, html):
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html, "links": re.findall(r"https?://\S+", text)})


class World:
    """Two copies of the web app and one worker that share everything except their memory."""

    def __init__(self, apps, photos):
        self.apps, self.photos = apps, photos
        self.x = apps[0].state.x
        self.http = [httpx.AsyncClient(transport=httpx.ASGITransport(app=a), base_url="http://test", headers={"x-sherlost": "1"}) for a in apps]
        eyes = PretendEyes()

        async def think(work, *args):
            return work(*args)

        self.seeing = PretendSeeing(self.x.store, photos, self.x.vectors, self.x.line, eyes, think)
        self.letters = Letters("http://test", self.x.people, self.x.store, self.x.line, self.x.passport, PretendPost())
        self.people = {}

    def as_(self, who: str) -> dict:
        account = self.people[who]
        return {"authorization": f"Bearer {self.x.passport.write(account.id, account.era)}"}

    async def mails(self) -> list[dict]:
        """Sends every mail that is waiting, to a list instead of a mail server."""
        self.letters.post.sent.clear()
        while job := await self.x.line.take(1, (MAIL,)):
            await self.letters.send(job.topic, job.body)
            await self.x.line.done(job)
        return list(self.letters.post.sent)

    async def call(self, who, method, path, copy=0, **kw):
        return await self.http[copy].request(method, path, headers=self.as_(who) if who else None, **kw)

    async def work(self):
        """Does everything that is waiting in the line."""
        done = 0
        while job := await self.x.line.take(wait_ms=1):
            await self.seeing.do(job.topic, job.body)
            await self.x.line.done(job)
            done += 1
        return done

    async def hand_in(self, photo: bytes, who="sam", hours=1.0, org="riverside", place="library", id=None):
        id = id or new_id()
        at = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
        r = await self.call(who, "PUT", f"/v1/{org}/items/{id}", files={"photo": ("p.jpg", photo, "image/jpeg")}, data={"place": place, "found_at": at})
        assert r.status_code == 202, r.text
        return str(id)

    async def lose(self, photo: bytes | None, who="mila", hours=3.0, org="riverside", describe=""):
        id = new_id()
        at = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
        files = [("photos", ("p.jpg", photo, "image/jpeg"))] if photo else None
        r = await self.call(who, "PUT", f"/v1/{org}/reports/{id}", files=files, data={"lost_at": at, "describe": describe})
        assert r.status_code == 202, r.text
        return str(id)


@pytest.fixture(scope="session")
async def world():
    from sherlost.api.main import build

    names = [f"sherlost_test_{uuid.uuid4().hex[:8]}" for _ in range(2)]
    admin = await asyncpg.connect(f"{PG}/postgres")
    for name in names:
        await admin.execute(f"CREATE DATABASE {name}")
    # Two shards. Their "read-only copies" are the same databases through a connection that refuses to write.
    urls = [f"{PG}/{n}" for n in names]
    replicas = [f"{u}?default_transaction_read_only=on" for u in urls]
    settings = Settings(databases=urls, replicas=replicas, redis=REDIS, vectors=QDRANT, secret="t" * 40, demo=True, s3_url="http://nowhere",
                        url="http://test", mail="smtp://nowhere", google_id="sherlost-client", google_secret="hush")
    photos, collection = MemoryPhotos(), f"test-{uuid.uuid4().hex[:8]}"
    apps = [build(settings), build(settings)]
    for app in apps:
        app.state.x.photos = photos
        app.state.x.vectors.name = collection
    await apps[0].state.x.line.redis.flushdb()
    async with apps[0].router.lifespan_context(apps[0]), apps[1].router.lifespan_context(apps[1]):
        w = World(apps, photos)
        places = [{"id": "library", "name": "Library"}]
        await w.x.store.save_org(Org("riverside", "Riverside University", 0, 0.8, 0.12, True, 90, places))
        await w.x.store.save_org(Org("station", "Central Station", 1, 0.8, 0.12, True, 90, places))
        for name, org, role in (("mila", "riverside", None), ("sam", "riverside", None), ("joris", "riverside", "desk"), ("ada", "riverside", "manager"),
                                ("noor", "station", None), ("kees", "station", "desk")):
            w.people[name] = await w.x.people.join(name.capitalize(), f"{name}@example.org", "a long enough password", confirmed=True)
            if role:
                await w.x.people.appoint(org, w.people[name].id, Role(role))
                w.people[name] = await w.x.people.account(w.people[name].id, fresh=True)
        yield w
        await w.x.vectors.http.delete(f"/collections/{collection}")
    for name in names:
        await admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
    await admin.close()
