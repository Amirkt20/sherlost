"""Places: finding one, opening your own, and everything a manager arranges."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..core.people import clean_domain, clean_name
from ..core.things import NotAllowed, Role
from .deps import Busy, Confirmed, Guest, Manager, Me, Own, TheOrg, X
from .views import show_org

places = APIRouter(prefix="/v1")


class Facts(BaseModel):
    name: str = Field(max_length=200)
    desk: str = Field("", max_length=140)
    hours: str = Field("", max_length=140)
    spots: list[str] = Field(max_length=60)


class Change(Facts):
    domains: list[str] = Field([], max_length=20)


class NewInvite(BaseModel):
    role: Role


class NewRole(BaseModel):
    role: Role


def named(spots: list[str], old: list[dict] = ()) -> list[dict]:
    """Spots keep their id when only the list changes, because things that were found there point to it."""
    known, out, used = {p["name"].lower(): p["id"] for p in old}, [], set()
    for name in dict.fromkeys(clean_name(s) for s in spots if s.strip()):
        plain = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("-") or "spot"
        id, n = known.get(name.lower(), plain), 2
        while id in used:
            id, n = f"{plain}-{n}", n + 1
        used.add(id)
        out.append({"id": id, "name": name})
    if not out:
        raise NotAllowed("Name at least one spot where people find things, such as the entrance.")
    return out


@places.get("/places")
async def find(x: X, _: Me, say: Annotated[str, Query(max_length=80)] = ""):
    return {"places": [{"id": o.id, "name": o.name, "desk": o.desk} for o in await x.people.places(say)]}


@places.post("/places", status_code=201)
async def open_place(body: Facts, x: X, who: Confirmed):
    if not await x.line.allow(f"place:{who.id}", 3, 86_400):
        raise Busy("You opened a few places today. Please come back tomorrow.")
    return show_org(await x.people.open_place(who, body.name, body.desk.strip(), body.hours.strip(), named(body.spots)))


@places.get("/places/{org}")
async def front_door(org: TheOrg, x: X, who: Guest):
    """What somebody sees who scans the poster, also before signing in."""
    facts = await x.store.shelf_facts(org)
    return show_org(org) | {"waiting": facts["total"], "role": who.at(org).role if who else None}


@places.patch("/{org}/place")
async def change(org: TheOrg, body: Change, x: X, who: Manager):
    domains = list(dict.fromkeys(clean_domain(d) for d in body.domains if d.strip()))
    changed = replace(org, name=clean_name(body.name), desk=body.desk.strip(), hours=body.hours.strip(), places=named(body.spots, org.places), domains=domains)
    await x.store.save_org(changed)
    return show_org(changed)


class Sure(BaseModel):
    name: str = Field(max_length=200)


@places.delete("/{org}/place")
async def close(org: TheOrg, body: Sure, x: X, _: Manager, who: Own):
    if body.name.strip() != org.name:
        raise NotAllowed("Type the name of the place exactly as it is written.")
    await x.people.close_place(org)
    return {}


@places.get("/{org}/staff")
async def staff(org: TheOrg, x: X, who: Manager):
    return {"staff": await x.people.staff(org)}


@places.post("/{org}/invites", status_code=201)
async def invite(org: TheOrg, body: NewInvite, x: X, who: Manager):
    if body.role == Role.MEMBER:
        raise NotAllowed("Nobody needs an invitation to look for their things.")
    return {"link": f"{x.settings.url}/join/{await x.people.invite(org, body.role, who.name)}"}


@places.put("/{org}/staff/{person}")
async def set_role(org: TheOrg, person: UUID, body: NewRole, x: X, who: Manager):
    await x.people.set_role(org, person, None if body.role == Role.MEMBER else body.role)
    return {"staff": await x.people.staff(org)}


@places.get("/invites/{token}")
async def invitation(token: str, x: X):
    return await x.people.invitation(token)


@places.post("/invites/{token}")
async def accept(token: str, x: X, who: Confirmed):
    return await x.people.accept(token, who)
