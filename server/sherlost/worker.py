"""The worker: takes photos from the line, looks at them, and compares them. Start as many as you need."""
from __future__ import annotations

import asyncio
import base64
import logging
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import uvicorn
from fastapi import FastAPI, Query, Response
from prometheus_client import CONTENT_TYPE_LATEST, Histogram, generate_latest

from . import logs
from .app.letters import Letters
from .app.seeing import Seeing
from .infra.database import Database
from .infra.directory import Directory
from .infra.line import MAIL, Line, forever
from .infra.passport import Passport
from .infra.photos import Photos
from .infra.post import Post
from .infra.store import Store
from .infra.vectors import Vectors
from .settings import Settings
from .vision import Eyes

log = logging.getLogger("sherlost.worker")
JOB = Histogram("sherlost_job_seconds", "Time per job", ["topic", "result"], buckets=(0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32))


class Worker:
    def __init__(self, s: Settings):
        self.s = s
        self.eyes = Eyes(s.models, s.threads)
        self.heavy = ThreadPoolExecutor(1, "eyes")  # one photo at a time; more speed comes from more workers
        self.light = ThreadPoolExecutor(1, "words")  # so a search does not wait behind a photo
        self.line = Line(s.redis, s.copy)
        self.db = Database(s.databases, s.replicas, size=4)
        self.store = Store(self.db, self.line)
        self.photos = Photos(s.s3_url, s.s3_bucket)
        self.vectors = Vectors(s.vectors, s.vectors_key)
        self.seeing = Seeing(self.store, self.photos, self.vectors, self.line, self.eyes, self._think)
        self.letters = Letters(s.url, Directory(self.db, self.store), self.store, self.line, Passport(s.secret), Post(s.mail, s.mail_from))
        self.stopping = asyncio.Event()
        self.started, self.done, self.busy = time.time(), 0, ""

    async def _think(self, work, *args):
        return await asyncio.get_running_loop().run_in_executor(self.heavy, work, *args)

    async def run(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(sig, self.stopping.set)
        await self.db.open()
        await self.photos.open()
        await self.db.migrate()
        await asyncio.gather(self.photos.ready(), self.vectors.ready(), self.line.ready())
        server = uvicorn.Server(uvicorn.Config(self._http(), host="0.0.0.0", port=9000, log_config=None, access_log=False))
        server.install_signal_handlers = lambda: None
        side = [asyncio.create_task(t) for t in (
            server.serve(), forever("heartbeat", self._here, 4), forever("outbox", self._relay, 3), forever("mail", self._mail, 0.05),
            forever("housekeeping", self._tidy, 600))]
        log.info("ready")
        while not self.stopping.is_set():
            try:
                await self._one()
            except Exception as error:  # the line is away for a moment: keep the worker, try again
                log.warning("cannot take work: %s: %s", type(error).__name__, error)
                await asyncio.sleep(1)
        server.should_exit = True
        for task in side[1:]:
            task.cancel()
        await asyncio.gather(*side, return_exceptions=True)
        await asyncio.gather(self.db.close(), self.photos.close(), self.vectors.close(), self.line.close())
        log.info("stopped")

    async def _one(self):
        job = await self.line.take()
        if not job:
            return
        self.busy, start = job.topic, time.perf_counter()
        alive = asyncio.create_task(forever("sign of life", lambda: self.line.still_busy(job), 20))
        try:
            await self.seeing.do(job.topic, job.body)
        except Exception:  # stays in the line; another worker tries it again after a minute
            log.exception("%s %s failed on try %s", job.topic, job.body, job.tries)
            JOB.labels(job.topic, "failed").observe(time.perf_counter() - start)
        else:
            await self.line.done(job)
            JOB.labels(job.topic, "done").observe(time.perf_counter() - start)
            self.done += 1
            await self.line.count(job.topic.split(":")[0])
        finally:
            alive.cancel()
            self.busy = ""

    # --- small tasks beside the photos ---

    async def _here(self):
        await self.line.here("worker", {"since": self.started, "done": self.done, "busy": self.busy})

    async def _relay(self):
        for n in range(len(self.s.databases)):
            await self.store.relay(n)

    async def _mail(self):
        job = await self.line.take(5000, (MAIL,))
        if job:
            try:
                await self.letters.send(job.topic, job.body)
            except Exception as error:  # stays in the line; it is sent again after a minute
                return log.warning("%s was not sent on try %s: %s: %s", job.topic, job.tries, type(error).__name__, error)
            await self.line.done(job)

    async def _tidy(self):
        """Makes next month's partitions and lets go of what nobody collected in time."""
        await self.db.migrate()
        for org in await self.store.pick_orgs("ORDER BY id"):
            await self.seeing.let_go(org, datetime.now(UTC) - timedelta(days=org.keep_days))

    def _http(self) -> FastAPI:
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @app.get("/understand")
        async def understand(say: str = Query(min_length=2, max_length=200)):
            vector = await asyncio.get_running_loop().run_in_executor(self.light, self.eyes.understand, say)
            return {"vector": base64.b64encode(vector.astype("<f4").tobytes()).decode()}

        @app.get("/healthz")
        async def healthz():
            return {"ok": True}

        @app.get("/metrics")
        async def metrics():
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

        return app


def main():
    logs.start()
    asyncio.run(Worker(Settings()).run())


if __name__ == "__main__":
    main()
