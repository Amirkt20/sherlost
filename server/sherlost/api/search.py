"""Searching the shelf in your own words."""
from __future__ import annotations

import base64
import logging

import httpx
import numpy as np
from redis.exceptions import RedisError

from ..core.kinds import fitting
from ..core.things import Item, ItemStatus, Org
from ..infra.line import Line
from ..infra.store import Store
from ..infra.vectors import Vectors

log = logging.getLogger("sherlost.search")
WEEK = 7 * 86_400
FITS, NEAR = 0.24, 0.20  # measured with tools/bench.py: right answers lie between 0.21 and 0.40, others mostly below 0.20


class Search:
    def __init__(self, http: httpx.AsyncClient, eyes: str, vectors: Vectors, line: Line, store: Store):
        self.http, self.eyes, self.vectors, self.line, self.store = http, eyes, vectors, line, store

    async def by_words(self, org: Org, say: str) -> tuple[list[Item], bool]:
        """What fits the words, best first. When nothing really fits, the few that come closest."""
        try:
            hits = await self.vectors.near(org.id, "found", await self._vector(say), most=24)
        except httpx.HTTPError as error:
            log.warning("no worker or no index right now, so this search is a plain one: %s: %s", type(error).__name__, error)
            return await self._plainly(org, say)
        items = await self.store.items(org, [h.id for h in hits])
        # The index may be a moment behind. The database is not, so it has the last word on what is on the shelf.
        shelf = [(items[h.id], h.look) for h in hits if h.id in items and items[h.id].status == ItemStatus.SHELF]
        best = max((look for _, look in shelf), default=0)
        exact = best >= FITS
        return [i for i, look in shelf if look >= max(NEAR, best - 0.06)][: None if exact else 4], exact

    async def _plainly(self, org: Org, say: str) -> tuple[list[Item], bool]:
        """A simple answer now is better than a clever one never."""
        shelf = [(fitting(say, i.kind, i.colours), i) for i in await self.store.shelf(org, None, None, 300)]
        best = max((n for n, _ in shelf), default=0)
        return [i for n, i in shelf if n == best][:24] if best else [], best > 0

    async def _vector(self, say: str) -> np.ndarray:
        """The workers understand text. The same words always give the same answer, so all copies share a memory."""
        key = "say:" + " ".join(say.lower().split())
        try:
            known = await self.line.redis.get(key)
        except RedisError:
            known = None
        if known is None:
            answer = await self.http.get(f"{self.eyes}/understand", params={"say": say}, timeout=httpx.Timeout(5, connect=1.5))
            answer.raise_for_status()
            known = answer.json()["vector"]
            try:
                await self.line.redis.set(key, known, ex=WEEK)
            except RedisError:
                pass
        return np.frombuffer(base64.b64decode(known), "<f4")
