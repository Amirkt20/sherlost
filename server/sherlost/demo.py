"""Fills an empty Sherlost with demo people, places and photos, through the same doors that everybody uses.

With DEMO=0 it does the opposite: the demo people and their places leave.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from . import logs
from .core.ids import new_id
from .core.things import NotAllowed, Org, Role
from .core.visitors import PASSWORD, PEOPLE, SHARED
from .infra.database import Database
from .infra.directory import Directory
from .infra.line import Line, patiently
from .infra.store import Store
from .settings import Settings

log = logging.getLogger("sherlost.demo")


async def clear(people: Directory, store: Store, places: list[str]):
    """The password of the demo people is public. A demo place stays when somebody real has become its manager."""
    gone = 0
    for org in await store.pick_orgs("WHERE id = ANY($1)", places):
        if all(s["email"] in SHARED for s in await people.staff(org) if s["role"] == Role.MANAGER):
            await people.close_place(org)
            gone += 1
    for id in await store.db.shard(0).fetch("SELECT id FROM people WHERE email = ANY($1)", list(SHARED)):
        await people.leave(id["id"])
        gone += 1
    log.info("the demo is off: %s demo people and places left", gone)


async def main():
    logs.start()
    s = Settings()
    folder, url = Path(os.getenv("DEMO_DIR", "demo")), os.getenv("API_URL", "http://localhost:8000")
    story = json.loads((folder / "story.json").read_text())

    db, line = Database(s.databases, s.replicas, size=2), Line(s.redis, "demo")
    await patiently(db.open, db.migrate)
    store = Store(db, line)
    people = Directory(db, store)
    if not s.demo:
        await clear(people, store, [o["id"] for o in story["places"]])
        await db.close()
        return await line.close()
    known, accounts = {o.id for o in await store.pick_orgs("ORDER BY id")}, {}
    for p in PEOPLE:
        try:
            accounts[p["email"]] = await people.join(p["name"], p["email"], PASSWORD, confirmed=True)
        except NotAllowed:  # already there
            accounts[p["email"]] = await people.by_password(p["email"], PASSWORD)
    for n, o in enumerate(story["places"]):
        if o["id"] not in known:
            await store.save_org(Org(o["id"], o["name"], n % len(s.databases), 0.80, 0.12, True, 90, o["spots"], o["desk"], o["hours"], o["domains"]))
            for email, role in o["staff"].items():
                if accounts[email]:
                    await people.appoint(o["id"], accounts[email].id, Role(role))
    empty = not await db.shard(0).fetchval("SELECT EXISTS (SELECT 1 FROM items WHERE org = ANY($1))", [o["id"] for o in story["places"]])
    await db.close()
    await line.close()
    if not empty:
        return log.info("there are items already, nothing to add")

    async with httpx.AsyncClient(base_url=url, headers={"x-sherlost": "1"}, timeout=30, transport=httpx.AsyncHTTPTransport(retries=5)) as http:
        tokens = {}

        async def as_person(who: str) -> dict:
            if who not in tokens:
                answer = await http.post("/v1/session", json={"email": who, "password": PASSWORD})
                answer.raise_for_status()
                tokens[who] = answer.cookies["sherlost"]
                http.cookies.clear()
            return {"authorization": f"Bearer {tokens[who]}"}

        ago = lambda hours: (datetime.now(UTC) - timedelta(hours=hours)).isoformat()  # noqa: E731
        for f in story["found"]:
            photo = (folder / "found" / f"{f['photo']}.jpg").read_bytes()
            answer = await http.put(f"/v1/{f['at']}/items/{new_id()}", headers=await as_person(f["who"]), files={"photo": ("photo.jpg", photo, "image/jpeg")},
                                    data={"place": f["place"], "found_at": ago(f["hours"]), "note": f.get("note", "")})
            answer.raise_for_status()
        for r in story["lost"]:
            photos = [("photos", ("photo.jpg", (folder / "lost" / f"{p}.jpg").read_bytes(), "image/jpeg")) for p in r["photos"]]
            answer = await http.put(f"/v1/{r['at']}/reports/{new_id()}", headers=await as_person(r["who"]), files=photos or None,
                                    data={"place": r["place"], "lost_at": ago(r["hours"]), "describe": r["describe"]})
            answer.raise_for_status()
    log.info("added %s found things and %s reports", len(story["found"]), len(story["lost"]))


if __name__ == "__main__":
    asyncio.run(main())
