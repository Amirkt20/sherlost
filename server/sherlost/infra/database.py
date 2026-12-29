"""PostgreSQL: one pool per shard, a read-only copy where there is one, and the migrations."""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg

log = logging.getLogger("sherlost.database")
MIGRATIONS = Path(__file__).parents[2] / "migrations"


async def _prepare(conn: asyncpg.Connection):
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


class Database:
    def __init__(self, writers: list[str], readers: list[str], size: int = 8):
        self.urls, self.reader_urls, self.size = writers, readers, size
        self.writers: list[asyncpg.Pool] = []
        self.readers: list[asyncpg.Pool] = []

    async def open(self):
        options = dict(min_size=1, max_size=self.size, init=_prepare, command_timeout=15)
        for pools, urls in ((self.writers, self.urls), (self.readers, self.reader_urls)):
            for url in urls[len(pools):]:  # a second try goes on where the first one stopped
                pools.append(await asyncpg.create_pool(url, **options))
        self.readers = self.readers or self.writers

    async def close(self):
        for pool in {*self.writers, *self.readers}:
            await pool.close()

    def shard(self, n: int) -> asyncpg.Pool:
        return self.writers[n]  # no wrapping around: a missing shard is an error, never a wrong database

    def copy_of(self, n: int) -> asyncpg.Pool:
        """For lists that may be a moment behind. Never use it to read back your own change."""
        return self.readers[n]

    @asynccontextmanager
    async def change(self, n: int):
        async with self.shard(n).acquire() as conn, conn.transaction():
            yield conn

    async def migrate(self):
        """Safe to call from every copy at once: a lock lets one do the work while the others wait."""
        for n, pool in enumerate(self.writers):
            async with pool.acquire() as conn, conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(83746501)")
                await conn.execute("CREATE TABLE IF NOT EXISTS migrations (name text PRIMARY KEY, at timestamptz NOT NULL DEFAULT now())")
                done = {r["name"] for r in await conn.fetch("SELECT name FROM migrations")}
                for file in sorted(MIGRATIONS.glob("*.sql")):
                    if file.name not in done:
                        await conn.execute(file.read_text())
                        await conn.execute("INSERT INTO migrations (name) VALUES ($1)", file.name)
                        log.info("shard %s: applied %s", n, file.name)
                await conn.execute("SELECT add_month((date_trunc('month', now()) + make_interval(months => m))::date) FROM generate_series(-4, 2) m")
