"""The waiting line for the workers, and live messages to open screens. Both run on Redis."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass

import redis.asyncio as redis
from redis.exceptions import RedisError, ResponseError

log = logging.getLogger("sherlost.line")
GROUP = "eyes"
# Someone is waiting at the screen for the first line. The second line only makes answers more precise.
LINES = ("line:look", "line:compare")
MAIL = "line:mail"  # has its own line, so a slow mail server never holds up a photo
MOST_TRIES = 4


@dataclass(frozen=True)
class Job:
    line: str
    key: str
    topic: str
    body: dict
    tries: int = 1


class Line:
    def __init__(self, url: str, me: str):
        self.redis = redis.from_url(url, decode_responses=True, socket_timeout=15, socket_connect_timeout=3, health_check_interval=20)
        self.me = me

    async def close(self):
        await self.redis.aclose()

    async def ready(self):
        for line in (*LINES, MAIL):
            try:
                await self.redis.xgroup_create(line, GROUP, id="0", mkstream=True)
            except ResponseError as error:
                if "BUSYGROUP" not in str(error):
                    raise

    async def add(self, topic: str, body: dict):
        line = {"compare": LINES[1], "mail": MAIL}.get(topic.split(":")[0], LINES[0])
        await self.redis.xadd(line, {"topic": topic, "body": json.dumps(body)}, maxlen=200_000, approximate=True)

    async def take(self, wait_ms=2000, lines=LINES) -> Job | None:
        """The oldest job from the first line, then from the second. The line keeps it until done() is called."""
        for line in lines:
            if job := await self._read(line, None):
                return job
        for line in lines:
            if job := await self._rescue(line):
                return job
        return await self._read(lines[0], wait_ms)

    async def _read(self, line: str, block: int | None) -> Job | None:
        got = await self.redis.xreadgroup(GROUP, self.me, {line: ">"}, count=1, block=block)
        return self._job(line, *got[0][1][0]) if got and got[0][1] else None

    async def _rescue(self, line: str, idle_ms=60_000) -> Job | None:
        """Takes over a job from a worker that stopped halfway. After a few tries it is put aside."""
        _, got, *_ = await self.redis.xautoclaim(line, GROUP, self.me, idle_ms, count=1)
        if not got:
            return None
        key, fields = got[0]
        info = await self.redis.xpending_range(line, GROUP, key, key, 1)
        tries = info[0]["times_delivered"] if info else 1
        job = self._job(line, key, fields, tries)
        if tries > MOST_TRIES:
            log.error("putting aside %s %s after %s tries", job.topic, job.body, tries - 1)
            await self.redis.xadd("line:aside", {"topic": job.topic, "body": json.dumps(job.body)}, maxlen=1000)
            await self.done(job)
            return None
        return job

    @staticmethod
    def _job(line, key, fields, tries=1) -> Job:
        return Job(line, key, fields["topic"], json.loads(fields["body"]), tries)

    async def still_busy(self, job: Job):
        """Without this sign of life, another worker takes the job over after a minute."""
        await self.redis.xclaim(job.line, GROUP, self.me, 0, [job.key], justid=True)

    async def done(self, job: Job):
        async with self.redis.pipeline(transaction=True) as p:
            await p.xack(job.line, GROUP, job.key).xdel(job.line, job.key).execute()

    async def length(self) -> dict[str, int]:
        return {line: await self.redis.xlen(line) for line in (*LINES, MAIL, "line:aside")}

    # --- a memory that all copies share ---
    # A copy that remembers things by itself would show old facts after another copy changed them.
    # The 2 goes up when the shape of the facts changes, so an old copy never reads what a new one wrote.

    async def recall(self, key: str) -> dict | None:
        try:
            known = await self.redis.get(f"know:2:{key}")
        except RedisError:
            return None  # then the database answers
        return json.loads(known) if known else None

    async def keep(self, key: str, facts: dict, seconds=30):
        try:
            await self.redis.set(f"know:2:{key}", json.dumps(facts, default=str), ex=seconds)
        except RedisError:
            pass

    async def drop(self, key: str):
        try:
            await self.redis.delete(f"know:2:{key}")
        except RedisError as error:
            log.warning("could not forget %s, it is right again within half a minute: %s", key, error)

    # --- live messages ---

    async def tell(self, who: str, what: dict):
        """who is a person's id or 'desk:<org>'. A missed message is no problem: screens also refresh by themselves."""
        try:
            await self.redis.publish(f"live:{who}", json.dumps(what))
        except RedisError as error:
            log.warning("live message not sent: %s", error)

    async def listen(self, *whos: str):
        async with self.redis.pubsub() as channel:
            await channel.subscribe(*(f"live:{w}" for w in whos))
            while True:
                message = await channel.get_message(ignore_subscribe_messages=True, timeout=10)
                yield json.loads(message["data"]) if message else None

    # --- who is running ---

    async def here(self, role: str, facts: dict, seconds=15):
        await self.redis.set(f"copy:{role}:{self.me}", json.dumps(facts), ex=seconds)

    async def copies(self) -> list[dict]:
        keys = [k async for k in self.redis.scan_iter("copy:*", count=200)]
        values = await self.redis.mget(keys) if keys else []
        return sorted(({"role": k.split(":")[1], "name": k.split(":", 2)[2], **json.loads(v)} for k, v in zip(keys, values) if v), key=lambda c: (c["role"], c["name"]))

    async def count(self, what: str, by=1):
        minute = int(time.time() // 60)
        async with self.redis.pipeline(transaction=False) as p:
            await p.incrby(f"count:{what}:{minute}", by).expire(f"count:{what}:{minute}", 1900).execute()

    async def counts(self, what: str, minutes=30) -> list[int]:
        now = int(time.time() // 60)
        got = await self.redis.mget([f"count:{what}:{m}" for m in range(now - minutes + 1, now + 1)])
        return [int(v or 0) for v in got]

    async def allow(self, key: str, most: int, seconds: int) -> bool:
        """A simple limit per person that all copies share."""
        window = int(time.time() // seconds)
        try:
            async with self.redis.pipeline(transaction=True) as p:
                used, _ = await p.incr(f"limit:{key}:{window}").expire(f"limit:{key}:{window}", seconds * 2).execute()
            return used <= most
        except RedisError:
            return True  # the limit protects the app; it must not be the thing that stops it


async def forever(name: str, step, pause: float):
    """Runs a small task again and again, also after an error."""
    while True:
        try:
            await step()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning("%s: %s: %s", name, type(error).__name__, error)
        await asyncio.sleep(pause)


async def patiently(*steps, seconds=90):
    """When a whole cluster starts at once, the stores may need a moment longer than the app. So the order does not matter."""
    until = time.monotonic() + seconds
    for step in steps:
        while True:
            try:
                await step()
                break
            except Exception as error:
                if time.monotonic() > until:
                    raise
                log.info("waiting for a store that is still starting: %s: %s", type(error).__name__, error)
                await asyncio.sleep(1)
