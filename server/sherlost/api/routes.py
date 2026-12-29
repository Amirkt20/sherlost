"""Lost, found, claimed and returned. One step of the process is one address, guarded by the role that takes it."""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..core import rules
from ..core.ids import born
from ..core.kinds import COLOURS, KINDS, PRIVATE
from ..core.things import Claim, ClaimStatus, Item, ItemStatus, NotAllowed, NotFound, Org, Person, Report, ReportStatus
from .deps import Busy, Confirmed, Desk, Insider, Manager, Member, Services, TheOrg, X
from .views import show_claim, show_item, show_match, show_org, show_report

routes = APIRouter(prefix="")
PAGE = 48


class Correction(BaseModel):
    kind: Literal[tuple(KINDS)]
    colours: list[Literal[COLOURS]] = Field(max_length=3)
    private: bool | None = None


class NewClaim(BaseModel):
    item: UUID
    report: UUID | None = None
    answer: str = Field(min_length=1, max_length=300)


class Code(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class Rules(BaseModel):
    tell_from: float = Field(ge=0.5, le=0.99)
    show_from: float = Field(ge=0.05, le=0.9)
    self_service: bool
    keep_days: int = Field(ge=7, le=730)


# --- checks that several addresses share ---


def moment(text: str, name: str) -> datetime:
    try:
        at = datetime.fromisoformat(text)
    except ValueError:
        raise NotAllowed(f"The {name} is not a valid date and time.") from None
    at = at if at.tzinfo else at.replace(tzinfo=UTC)
    if at > datetime.now(UTC) + timedelta(minutes=10):
        raise NotAllowed(f"The {name} is in the future.")
    if at < datetime.now(UTC) - timedelta(days=366):
        raise NotAllowed(f"The {name} is more than a year ago.")
    return at


def fresh(id: UUID):
    """The phone makes the id, so sending the same form twice cannot create two things. It has to be a new one."""
    if id.version != 7 or abs((datetime.now(UTC) - born(id)).total_seconds()) > 86_400:
        raise NotAllowed("The id must be a new UUID version 7.")


def english(text: str):
    if not rules.readable(text):
        raise NotAllowed("Please describe it in English. That is the only language we understand for now.")


async def upload(x: Services, file: UploadFile, key: str):
    if file.size and file.size > x.settings.max_upload:
        raise NotAllowed(f"The photo is larger than {x.settings.max_upload // 1048576} MB.")
    data = await file.read()
    if len(data) < 100:
        raise NotAllowed("The photo is empty.")
    await x.photos.put(key, data, "application/octet-stream")


async def room_in_line(x: Services, who: Person):
    if not await x.line.allow(f"upload:{who.id}", 200 if who.staff else 30, 600):
        raise Busy("You sent a lot of photos in a short time. Please wait a few minutes.")
    try:
        full = (await x.line.length())["line:look"] > x.settings.max_queue
    except Exception:
        full = False  # the outbox keeps the work safe while the queue is away
    if full:
        raise Busy("It is very busy. Please try again in a minute.")


def known_place(org: Org, id: str):
    if org.places and id not in {p["id"] for p in org.places}:
        raise NotAllowed("Choose one of the places in the list.")


async def image(x: Services, key: str, cache: str) -> Response:
    data = await x.photos.get(key)
    if data is None:
        raise NotFound("This picture was removed.")
    return Response(data, media_type="image/webp" if key.endswith("webp") else "image/jpeg", headers={"cache-control": cache})


async def mine_only[T](thing: T, owner: str, who: Person) -> T:
    if owner != who.id:
        raise NotAllowed("This id is already in use.")
    return thing


async def own_report(org: Org, id: UUID, x: Services, who: Person) -> Report:
    report = await x.store.report(org, id)
    if report.owner != who.id and not who.staff:
        raise NotFound("This report does not exist.")  # do not even tell that it exists
    return report


async def decided(org: Org, x: Services, who: Person, claim: Claim):
    await x.line.tell(claim.owner, {"claim": str(claim.id), "news": claim.status})
    await x.line.tell(f"desk:{org.id}", {"claim": str(claim.id)})
    return show_claim(claim, who)


# --- the shelf ---


@routes.get("/v1/{org}/shelf")
async def shelf(org: TheOrg, x: X, who: Member, before: UUID | None = None, kind: str | None = None, say: Annotated[str | None, Query(max_length=200)] = None):
    facts = await x.store.shelf_facts(org)
    if say and len(say.strip()) >= 2:
        english(say)
        items, exact = await x.search.by_words(org, say.strip())
        return {"items": [show_item(i, org, who) for i in items], "exact": exact, "next": None, **facts}
    items = await x.store.shelf(org, before, kind, PAGE + 1)
    return {"items": [show_item(i, org, who) for i in items[:PAGE]], "next": str(items[PAGE - 1].id) if len(items) > PAGE else None, **facts}


@routes.get("/img/{org}/{name}.webp")
async def public_image(org: TheOrg, name: UUID, x: X):
    item = await x.store.item(org, name)
    if item.private or item.status in (ItemStatus.LOOKING, ItemStatus.UNREADABLE, ItemStatus.EXPIRED):
        raise NotFound("There is no public picture of this item.")
    # One hour, not forever: the desk can still decide to hide a picture.
    return await image(x, f"{org.id}/items/{name}/cut.webp", "public, max-age=3600")


# --- I found something ---


@routes.put("/v1/{org}/items/{id}", status_code=202)
async def hand_in(org: TheOrg, id: UUID, x: X, who: Member, photo: Annotated[UploadFile, File()], place_: Annotated[str, Form(alias="place")],
                  found_at: Annotated[str, Form()], note: Annotated[str, Form(max_length=300)] = ""):
    fresh(id)
    at = moment(found_at, "time you found it")
    known_place(org, place_)
    if known := (await x.store.items(org, [id])).get(id):  # sent twice: the first one counts
        return show_item(await mine_only(known, known.finder, who), org, who)
    await room_in_line(x, who)
    key = f"{org.id}/items/{id}/upload"
    await upload(x, photo, key)
    await x.store.add_item(org, Item(id, org.id, ItemStatus.LOOKING, place_, at, who.id, who.name, key, note.strip()))
    return show_item(await x.store.item(org, id), org, who)


@routes.get("/v1/{org}/items/{id}")
async def one_item(org: TheOrg, id: UUID, x: X, who: Member):
    item = await x.store.item(org, id)
    out = show_item(item, org, who)
    if who.staff:
        out["history"] = [h | {"at": h["at"].isoformat()} for h in await x.store.history(org, id)]
    return out


@routes.patch("/v1/{org}/items/{id}")
async def correct(org: TheOrg, id: UUID, body: Correction, x: X, who: Member):
    item = await x.store.item(org, id)
    if who.id != item.finder and not who.staff:
        raise NotAllowed("Only the finder and the desk can correct this.")
    # Anyone who may correct can hide the picture. Only the desk can show a hidden one, and never of a key or a card.
    private = body.private if who.staff and body.private is not None else item.private or bool(body.private)
    private = private or body.kind in PRIVATE
    await x.store.correct_item(org, id, who.name, body.kind, body.colours, private)
    return show_item(await x.store.item(org, id), org, who)


@routes.get("/v1/{org}/items/{id}/{which}")
async def item_photo(org: TheOrg, id: UUID, which: str, x: X, who: Member):
    item = await x.store.item(org, id)
    if who.id != item.finder and not who.staff:
        raise NotAllowed("Only the finder and the desk can see this photo.")
    name = {"photo": "photo.jpg", "cut": "full.webp"}.get(which)
    if not name:
        raise NotFound("There is no such picture.")
    return await image(x, f"{org.id}/items/{id}/{name}", "private, max-age=3600")


# --- I lost something ---


@routes.put("/v1/{org}/reports/{id}", status_code=202)
async def report_loss(org: TheOrg, id: UUID, x: X, who: Insider, lost_at: Annotated[str, Form()], describe: Annotated[str, Form(max_length=300)] = "",
                      place_: Annotated[str, Form(alias="place")] = "", photos: Annotated[list[UploadFile] | None, File()] = None):
    fresh(id)
    at, photos = moment(lost_at, "time you lost it"), photos or []
    if place_:
        known_place(org, place_)
    if not photos and len(describe.strip()) < 3:
        raise NotAllowed("Add a photo or describe what you lost.")
    if not photos:
        english(describe)
    if len(photos) > 3:
        raise NotAllowed("Three photos are enough.")
    if known := (await x.store.reports(org, [id])).get(id):
        return show_report(await mine_only(known, known.owner, who), org)
    await room_in_line(x, who)
    keys = [{"key": f"{org.id}/reports/{id}/upload-{n}"} for n in range(len(photos))]
    await asyncio.gather(*(upload(x, f, k["key"]) for f, k in zip(photos, keys)))
    await x.store.add_report(org, Report(id, org.id, ReportStatus.OPEN, place_ or None, at, who.id, who.name, describe.strip(), photos=keys))
    return show_report(await own_report(org, id, x, who), org)


@routes.get("/v1/{org}/reports/{id}")
async def one_report(org: TheOrg, id: UUID, x: X, who: Member):
    report = await own_report(org, id, x, who)
    matches = await x.store.matches_for(org, id)
    items = await x.store.items(org, [m["item"] for m in matches])
    claims = {c.item: c for c in await x.store.claims(org, owner=report.owner) if c.report == id or c.item in items}
    return show_report(report, org) | {"matches": [
        {"item": show_item(items[m["item"]], org, who), **show_match(m), "claim": show_claim(claims[m["item"]], who) if m["item"] in claims else None}
        for m in matches]}


@routes.get("/v1/{org}/reports/{id}/photos/{n}")
async def report_photo(org: TheOrg, id: UUID, n: int, x: X, who: Member):
    report = await own_report(org, id, x, who)
    if not 0 <= n < len(report.photos) or "cut" not in report.photos[n]:
        raise NotFound("This picture does not exist.")
    return await image(x, report.photos[n]["cut"], "private, max-age=3600")


@routes.delete("/v1/{org}/reports/{id}")
async def close(org: TheOrg, id: UUID, x: X, who: Member):
    await own_report(org, id, x, who)
    await x.store.close_report(org, id)
    return {}


@routes.post("/v1/{org}/reports/{id}/refuse/{item}")
async def not_mine(org: TheOrg, id: UUID, item: UUID, x: X, who: Member):
    await own_report(org, id, x, who)
    await x.store.refuse_match(org, item, id)
    return {}


@routes.get("/v1/{org}/mine")
async def mine(org: TheOrg, x: X, who: Member):
    lost, found, claims = await asyncio.gather(x.store.lost_by(org, who), x.store.found_by(org, who), x.store.claims(org, owner=who.id))
    best = await x.store.best_matches(org, [r.id for r in lost])
    items = await x.store.items(org, [c.item for c in claims])
    return {
        "lost": [show_report(r, org) | {"matches": best.get(r.id, {}).get("n", 0), "clear": bool(best.get(r.id, {}).get("clear"))} for r in lost],
        "found": [show_item(i, org, who) for i in found],
        "claims": [show_claim(c, who) | {"thing": show_item(items[c.item], org, who)} for c in claims],
    }


# --- claiming and handing over ---


@routes.post("/v1/{org}/claims", status_code=201)
async def claim(org: TheOrg, body: NewClaim, x: X, who: Insider, _: Confirmed):
    if body.report:
        await own_report(org, body.report, x, who)
    if not await x.line.allow(f"claim:{who.id}", 8, 3600):
        raise Busy("You claimed many things in the last hour. Please go to the desk.")
    made = await x.store.claim(org, who, body.item, body.report, body.answer.strip())
    await x.line.tell(f"desk:{org.id}", {"claim": str(made.id)})
    return show_claim(made, who)


@routes.get("/v1/{org}/desk")
async def the_desk(org: TheOrg, x: X, who: Desk):
    claims = await x.store.claims(org, open_only=True)
    items = await x.store.items(org, [c.item for c in claims])
    reports = await x.store.reports(org, [c.report for c in claims if c.report])
    matches = {c.id: await x.store.match(org, c.item, c.report) for c in claims if c.report}
    def full(c: Claim):
        r, m = reports.get(c.report), matches.get(c.id)
        return show_claim(c, who) | {"thing": show_item(items[c.item], org, who), "lost": show_report(r, org) if r else None, "match": show_match(m) if m else None}
    return {"waiting": [full(c) for c in reversed(claims) if c.status == ClaimStatus.WAITING], "ready": [full(c) for c in claims if c.status == ClaimStatus.APPROVED]}


@routes.get("/v1/{org}/desk/items")
async def all_items(org: TheOrg, x: X, who: Desk, before: UUID | None = None):
    items = await x.store.shelf(org, before, None, PAGE + 1, everything=True)
    return {"items": [show_item(i, org, who) for i in items[:PAGE]], "next": str(items[PAGE - 1].id) if len(items) > PAGE else None}


@routes.post("/v1/{org}/claims/{id}/approve")
async def approve(org: TheOrg, id: UUID, x: X, who: Desk):
    return await decided(org, x, who, await x.store.approve(org, who, id))


@routes.post("/v1/{org}/claims/{id}/decline")
async def decline(org: TheOrg, id: UUID, x: X, who: Desk):
    return await decided(org, x, who, await x.store.decline(org, who, id))


@routes.post("/v1/{org}/handovers")
async def hand_over(org: TheOrg, body: Code, x: X, who: Desk):
    if not await x.line.allow(f"code:{who.id}", 60, 600):
        raise Busy("Too many codes in a short time. Please wait a few minutes.")
    claim, others = await x.store.hand_over(org, who, body.code)
    for owner in others:
        await x.line.tell(owner, {"claim": "", "news": "declined"})
    out = await decided(org, x, who, claim)
    return out | {"thing": show_item(await x.store.item(org, claim.item), org, who)}


# --- for the manager ---


@routes.get("/v1/{org}/numbers")
async def numbers(org: TheOrg, x: X, who: Manager, days: Annotated[int, Query(ge=1, le=365)] = 30):
    return await x.store.numbers(org, datetime.now(UTC) - timedelta(days=days))


@routes.get("/v1/{org}/first-steps")
async def first_steps(org: TheOrg, x: X, who: Manager):
    return {"steps": await x.store.first_steps(org)}


@routes.put("/v1/{org}/rules")
async def rules_(org: TheOrg, body: Rules, x: X, who: Manager):
    if body.show_from >= body.tell_from:
        raise NotAllowed("A match must be shown as a maybe before it is certain.")
    changed = replace(org, **body.model_dump())
    await x.store.save_org(changed)
    return show_org(changed)


@routes.get("/v1/{org}/engine")
async def engine(org: TheOrg, x: X, who: Manager):
    copies, line, looked, compared, vectors = await asyncio.gather(
        x.line.copies(), x.line.length(), x.line.counts("look"), x.line.counts("compare"), x.vectors.count())
    return {
        "copies": copies, "line": line, "looked": looked, "compared": compared, "vectors": vectors,
        "answered_by": x.settings.copy, "shards": len(x.settings.databases), "now": time.time(),
    }


@routes.get("/v1/{org}/live")
async def live(org: TheOrg, x: X, who: Member, request: Request):
    """Tells open screens that something changed. The news itself is fetched the normal way."""
    async def news():
        yield "retry: 3000\nevent: hello\ndata: {}\n\n"  # some tunnels hold everything back, and then the screens hear nothing and ask more often
        async for message in x.line.listen(who.id, *([f"desk:{org.id}"] if who.staff else [])):
            yield f"data: {json.dumps(message)}\n\n" if message else ": still here\n\n"
    return StreamingResponse(news(), media_type="text/event-stream", headers={"cache-control": "no-store", "x-accel-buffering": "no"})
