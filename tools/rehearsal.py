"""Breaks things on purpose while people are using Sherlost, and checks that nobody notices.

    python tools/rehearsal.py                 where start.sh ran
    python tools/rehearsal.py --kubernetes    on the cluster that kubectl points to, also with an update in the middle

People keep clicking and photos keep coming in. Meanwhile there come more copies, a web copy and a worker die, and the
waiting line is gone for some seconds. At the end every request has to have an answer, and every photo a place on the shelf.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx

from load import person

DEMO = Path(__file__).parents[1] / "demo"
PASSWORD = "nobody notices anything"


def new_id() -> uuid.UUID:
    """A UUID version 7, the way the phone makes it."""
    n = int.from_bytes(int(time.time() * 1000).to_bytes(6, "big") + os.urandom(10), "big")
    return uuid.UUID(int=n & ~(0xF << 76) & ~(0x3 << 62) | 0x7 << 76 | 0x2 << 62)


def sh(*command: str, **env) -> str:
    done = subprocess.run(command, capture_output=True, text=True, env=os.environ | env)
    if done.returncode:
        raise RuntimeError(f"{' '.join(command)}: {done.stderr.strip()[-500:]}")
    return done.stdout.strip()


class Compose:
    """One computer with Docker."""
    app, mailbox = "http://localhost:8080", "http://localhost:8025"
    pause = 2.0  # seconds between two photos

    def prepare(self):  # all visitors come from this one computer, so its limit has to go up
        sh("docker", "compose", "up", "-d", "--no-deps", "--wait", "front", VISITOR_RATE="100000r/s")

    def more_copies(self) -> str:
        sh("docker", "compose", "up", "-d", "--no-deps", "--no-recreate", "--scale", "api=4", "--scale", "worker=2", "api", "worker")
        return "there are 4 copies of the web app and 2 workers now"

    def kill(self, what: str):
        sh("docker", "kill", sh("docker", "compose", "ps", "-q", what).split()[0])

    def pause_the_line(self, seconds: float):
        sh("docker", "compose", "stop", "queue")
        time.sleep(seconds)
        sh("docker", "compose", "start", "queue")

    def update(self):
        """Without Kubernetes, a new version means a moment of waiting, so that is not part of the test here."""

    def tidy(self):
        sh("docker", "compose", "up", "-d", "--no-deps", "--no-recreate", "--scale", "api=2", "--scale", "worker=1", "api", "worker")
        sh("docker", "compose", "up", "-d", "--no-deps", "--wait", "front")


class Cluster(Compose):
    """Kubernetes brings dead copies back by itself, and replaces them one by one for a new version."""
    pause = 0.3  # so the line becomes long enough for more workers

    def prepare(self):
        pass

    def more_copies(self) -> str:
        """Nobody asks for them here. Kubernetes has to see by itself that the line is long."""
        first, until = self.workers(), time.time() + 150
        if first > 1:
            return f"there are {first} workers already, because the photos of the demo came in a moment ago"
        while (n := self.workers()) < 2:
            if time.time() > until:
                raise SystemExit("The line is long, but no extra worker came.")
            time.sleep(1)
        return f"the line became long, and Kubernetes started more workers by itself: {n} are working now"

    @staticmethod
    def workers() -> int:
        return int(sh("kubectl", "get", "deployment/sherlost-worker", "-o", "jsonpath={.status.readyReplicas}") or 0)

    def kill(self, what: str):
        pod = sh("kubectl", "get", "pods", "-l", f"app.kubernetes.io/component={what}", "--field-selector=status.phase=Running", "-o", "name").split()[0]
        sh("kubectl", "delete", pod, "--grace-period=0", "--force")

    def pause_the_line(self, seconds: float):
        sh("kubectl", "scale", "statefulset/sherlost-queue", "--replicas=0")
        time.sleep(seconds)
        sh("kubectl", "scale", "statefulset/sherlost-queue", "--replicas=1")

    def update(self):
        sh("kubectl", "rollout", "restart", "deployment/sherlost-api")
        sh("kubectl", "rollout", "status", "deployment/sherlost-api", "--timeout=180s")

    def tidy(self):
        pass


async def new_manager(http: httpx.AsyncClient, mailbox: str) -> str:
    """Somebody with a place of their own, so the demo stays as it is. Gives the id of the place."""
    email = f"rehearsal{int(time.time())}@example.org"
    (await http.post("/v1/accounts", json={"name": "Rehearsal", "email": email, "password": PASSWORD})).raise_for_status()
    async with httpx.AsyncClient(base_url=mailbox) as box:
        for _ in range(60):
            found = [m for m in (await box.get("/api/v1/messages?limit=50")).json()["messages"] if m["To"][0]["Address"] == email]
            if found:
                text = (await box.get(f"/api/v1/message/{found[0]['ID']}")).json()["Text"]
                (await http.post("/v1/account/confirm", json={"token": re.search(r"token=(\S+)", text)[1]})).raise_for_status()
                break
            await asyncio.sleep(1)
    place = await http.post("/v1/places", json={"name": "Rehearsal", "spots": ["Stage"]})
    place.raise_for_status()
    return place.json()["id"]


async def hand_in(http: httpx.AsyncClient, place: str, photo: bytes, seen: collections.Counter) -> str:
    """Tries again like the app does. The id stays the same, so a second try never makes a second item."""
    id = str(new_id())
    for _ in range(20):
        try:
            answer = await http.put(f"/v1/{place}/items/{id}", files={"photo": ("photo.jpg", photo, "image/jpeg")},
                                    data={"place": "stage", "found_at": datetime.now(UTC).isoformat()})
            seen[answer.status_code] += 1
            if answer.status_code == 202:
                return id
        except httpx.HTTPError as error:
            seen[type(error).__name__] += 1
        await asyncio.sleep(1)
    raise SystemExit("A photo could not be handed in.")


async def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--kubernetes", action="store_true")
    p.add_argument("--app")
    p.add_argument("--mailbox")
    p.add_argument("--people", type=int, default=20)
    p.add_argument("--photos", type=int, default=20)
    a = p.parse_args()
    stage = Cluster() if a.kubernetes else Compose()
    app, mailbox = a.app or stage.app, a.mailbox or stage.mailbox
    photos = [f.read_bytes() for f in sorted((DEMO / "found").glob("*.jpg"))]  # noqa: ASYNC240
    waits, clicks, uploads, start = [], collections.Counter(), collections.Counter(), time.time()

    def say(text: str):
        print(f"{time.time() - start:6.1f} s  {text}", flush=True)

    async def act(text: str, what, *args):
        say(text)
        if told := await asyncio.to_thread(what, *args):
            say(told)

    stage.prepare()
    browser = {"base_url": app, "timeout": 30, "headers": {"x-sherlost": "1"}}
    async with httpx.AsyncClient(**browser) as visitor, httpx.AsyncClient(**browser) as finder:
        (await visitor.post("/v1/session", json={"email": "mila@demo.example", "password": "just looking around"})).raise_for_status()
        place = await new_manager(finder, mailbox)
        stop = asyncio.Event()

        async def visit():
            while not stop.is_set():
                await person(visitor, "riverside-station", time.time() + 2, waits, clicks, 0.3)

        async def bring():
            ids = []
            for n in range(a.photos):
                ids.append(await hand_in(finder, place, photos[n % len(photos)], uploads))
                await asyncio.sleep(stage.pause)
            return ids

        people = [asyncio.create_task(visit()) for _ in range(a.people)]
        bringing = asyncio.create_task(bring())
        await asyncio.sleep(5)
        await act(f"{a.people} people are clicking and photos are coming in", stage.more_copies)
        await asyncio.sleep(8)
        await act("a web copy dies", stage.kill, "api")
        await asyncio.sleep(6)
        await act("a worker dies, in the middle of a photo", stage.kill, "worker")
        await asyncio.sleep(6)
        await act("the waiting line is gone for a few seconds", stage.pause_the_line, 4)
        await asyncio.sleep(4)
        if a.kubernetes:
            await act("a new version replaces the old one", stage.update)
        ids = await bringing
        say(f"all {len(ids)} photos are handed in")
        waiting = set(ids)
        until = time.time() + 420  # somebody else takes over the work of a dead worker after a minute
        while waiting and time.time() < until:
            for id in list(waiting):
                answer = await finder.get(f"/v1/{place}/items/{id}")
                if answer.status_code == 200 and answer.json()["status"] == "on_shelf":
                    waiting.remove(id)
            await asyncio.sleep(2)
        say(f"{len(ids) - len(waiting)} of {len(ids)} photos are on the shelf")
        stop.set()
        await asyncio.gather(*people)
        everything = (await finder.get(f"/v1/{place}/shelf")).json()
        await finder.request("DELETE", f"/v1/{place}/place", json={"name": "Rehearsal"})
        await asyncio.to_thread(stage.tidy)

    good, all_clicks = clicks[200], len(waits)
    waits.sort()
    half, most = (waits[int(all_clicks * share)] * 1000 for share in (0.5, 0.95))
    say(f"{all_clicks} clicks, {all_clicks - good} without an answer; half of them within {half:.0f} ms, 95% within {most:.0f} ms")
    print(json.dumps({"clicks": {str(k): v for k, v in clicks.most_common()}, "uploads": {str(k): v for k, v in uploads.most_common()}}))
    if waiting or good != all_clicks or len(everything["items"]) != len(ids):
        sys.exit("Somebody noticed.")
    print("Nobody noticed.")


if __name__ == "__main__":
    asyncio.run(main())
