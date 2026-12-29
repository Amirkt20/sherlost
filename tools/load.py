"""Many visitors at once. Shows how many answers per second Sherlost gives and how long people wait.

    python tools/load.py --url http://localhost:8080 --people 100 --seconds 20

One computer counts as one visitor for the front door, so raise its limit first:
    VISITOR_RATE=100000r/s docker compose up -d front
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import random
import time

import httpx

WORDS = ["blue backpack", "teddy bear", "red boots", "toy robot", "green speaker", "sunglasses", "a mug", "grey gloves", "umbrella", "alarm clock"]


async def person(http: httpx.AsyncClient, place: str, end: float, waits: list, seen: collections.Counter, pause: float):
    pictures = []
    while time.time() < end:
        dice = random.random()
        path = (f"/v1/{place}/shelf" if dice < 0.45 or not pictures else random.choice(pictures) if dice < 0.75
                else f"/v1/{place}/mine" if dice < 0.9 else f"/v1/{place}/shelf?say={random.choice(WORDS)}")
        start = time.perf_counter()
        try:
            answer = await http.get(path)
            seen[answer.status_code] += 1
            seen["copy " + answer.headers.get("x-served-by", "front")] += 1
            if answer.status_code != 200:
                seen[f"{answer.status_code} at {path}"] += 1
            if path.endswith("/shelf") and answer.status_code == 200:
                pictures = [i["image"] for i in answer.json()["items"] if i["image"] and i["image"].startswith("/img/")]
        except httpx.HTTPError as error:
            seen[type(error).__name__] += 1
        waits.append(time.perf_counter() - start)
        await asyncio.sleep(random.random() * 2 * pause)


async def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://localhost:8080")
    p.add_argument("--people", type=int, default=100)
    p.add_argument("--seconds", type=float, default=20)
    p.add_argument("--pause", type=float, default=0.5, help="average seconds between two clicks of one person")
    p.add_argument("--place", default="riverside-station")
    p.add_argument("--email", default="mila@demo.example")
    p.add_argument("--password", default="just looking around", help="the demo people share this one")
    a = p.parse_args()
    limits = httpx.Limits(max_connections=a.people, max_keepalive_connections=a.people)
    async with httpx.AsyncClient(base_url=a.url, timeout=20, limits=limits, headers={"x-sherlost": "1"}) as http:
        answer = await http.post("/v1/session", json={"email": a.email, "password": a.password})  # the cookie stays in this client
        answer.raise_for_status()
        waits, seen = [], collections.Counter()
        start = time.time()
        await asyncio.gather(*(person(http, a.place, start + a.seconds, waits, seen, a.pause) for _ in range(a.people)))
        took = time.time() - start
    waits.sort()
    good = seen[200]
    print(f"{good / took:.0f} good answers per second from {a.people} people; {len(waits) - good} of {len(waits)} went wrong")
    print(f"half of them within {waits[len(waits) // 2] * 1000:.0f} ms, 95% within {waits[int(len(waits) * 0.95)] * 1000:.0f} ms")
    print({str(k): v for k, v in seen.most_common()})


if __name__ == "__main__":
    asyncio.run(main())
