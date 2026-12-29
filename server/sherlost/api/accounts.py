"""Signing up, signing in, and looking after your own account."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import APIRouter, Cookie, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from ..core.kinds import COLOURS, KINDS
from ..core.things import Account, NotAllowed
from ..core.visitors import PASSWORD, PEOPLE, SHARED
from ..infra.passport import COOKIE, DAYS
from .deps import Busy, Doorway, Guest, Me, Own, Services, X
from .views import show_item, show_report

accounts = APIRouter(prefix="/v1")
STARTED = "sherlost-signin"


class NewAccount(BaseModel):
    name: str = Field(max_length=200)
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class SignIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class Address(BaseModel):
    email: str = Field(max_length=254)


class Link(BaseModel):
    token: str = Field(max_length=2000)


class Reset(Link):
    password: str = Field(max_length=200)


class NewPassword(BaseModel):
    old: str = Field("", max_length=200)
    password: str = Field(max_length=200)


class Profile(BaseModel):
    name: str = Field(max_length=200)
    mails: bool


def let_in(x: Services, door: str, response: Response, who: Account):
    safe = door.startswith("https://")
    response.set_cookie(COOKIE, x.passport.write(who.id, who.era), max_age=DAYS * 86_400, httponly=True, samesite="lax", secure=safe)


def show_account(who: Account) -> dict:
    return {"id": str(who.id), "name": who.name, "email": who.email, "confirmed": who.confirmed, "mails": who.mails, "has_password": who.has_password}


def local(path: str) -> str:
    """Only addresses inside the app, so a link to us can never send somebody on to another website."""
    return path if path.startswith("/") and not path.startswith(("//", "/\\")) and "\n" not in path else "/"


async def slow_down(x: Services, request: Request, what: str, who: str, most: int):
    """Guessing has to be slow: a limit per address, and a wider one per computer."""
    computer = request.headers.get("x-forwarded-for", request.client.host if request.client else "")
    if not await x.line.allow(f"{what}:{who.strip().lower()}", most, 900) or not await x.line.allow(f"{what}-from:{computer}", most * 8, 900):
        raise Busy("Too many tries. Please wait a quarter of an hour.")


@accounts.get("/me")
async def me(x: X, who: Guest, door: Doorway, request: Request, response: Response):
    if who and time.time() - request.state.since > 86_400 and "authorization" not in request.headers:
        let_in(x, door, response, who)  # whoever comes back now and then stays signed in
    places = await asyncio.gather(*(x.store.org(id) for id in who.roles)) if who else []
    return {
        "person": show_account(who) if who else None,
        "work": sorted(({"id": o.id, "name": o.name, "role": who.roles[o.id]} for o in places), key=lambda p: p["name"]),
        # Google only sends people back to an address that it knows, and it cannot know one that changes every time.
        "providers": [{"id": p.id, "name": p.name} for p in x.signin.providers.values() if not x.settings.borrowed or door != x.settings.url],
        "url": x.settings.url, "borrowed": x.settings.borrowed,
        "mail": bool(x.settings.mail), "mailbox": x.settings.test_mailbox or None, "contact": x.settings.contact or None,
        "demo": {"password": PASSWORD, "people": PEOPLE} if x.settings.demo else None,
        "kinds": sorted(KINDS), "colours": COLOURS,
    }


@accounts.post("/accounts", status_code=201)
async def sign_up(body: NewAccount, x: X, door: Doorway, request: Request, response: Response):
    await slow_down(x, request, "sign-up", "", 200)
    await slow_down(x, request, "sign-up-as", body.email, 10)
    who = await x.people.join(body.name, body.email, body.password)
    let_in(x, door, response, who)
    return show_account(who)


@accounts.post("/session")
async def sign_in(body: SignIn, x: X, door: Doorway, request: Request, response: Response):
    await slow_down(x, request, "sign-in", body.email, 10)
    who = await x.people.by_password(body.email, body.password)
    if who is None or who.email in SHARED and not x.settings.demo:
        raise NotAllowed("The e-mail address or the password is not right.")
    let_in(x, door, response, who)
    return show_account(who)


@accounts.delete("/session")
async def sign_out(response: Response):
    response.delete_cookie(COOKIE)
    return {}


# --- through Google, or through the account of an organisation ---


@accounts.get("/signin/{provider}")
async def start(provider: str, x: X, door: Doorway, then: Annotated[str, Query(max_length=300)] = "/"):
    try:
        address, note = await x.signin.start(provider, door, local(then))
    except (httpx.HTTPError, NotAllowed):
        return RedirectResponse("/signin?problem=" + quote("We cannot reach that service right now. Please try again."), 303)
    away = RedirectResponse(address, 303)
    away.set_cookie(STARTED, note, max_age=600, httponly=True, samesite="lax", secure=door.startswith("https://"), path="/v1/signin")
    return away


@accounts.get("/signin/{provider}/back")
async def back(provider: str, x: X, door: Doorway, code: Annotated[str, Query(max_length=4000)] = "", state: Annotated[str, Query(max_length=200)] = "",
               note: Annotated[str, Cookie(alias=STARTED)] = ""):
    try:
        if not code:
            raise NotAllowed("You did not finish signing in.")
        visitor, then = await x.signin.finish(provider, door, code, state, note)
        who = await x.people.by_provider(visitor.issuer, visitor.subject, visitor.email, visitor.name)
    except NotAllowed as error:
        home = RedirectResponse("/signin?problem=" + quote(str(error)), 303)
    except httpx.HTTPError:
        home = RedirectResponse("/signin?problem=" + quote("We cannot reach that service right now. Please try again."), 303)
    else:
        home = RedirectResponse(then, 303)
        let_in(x, door, home, who)
    home.delete_cookie(STARTED, path="/v1/signin")
    return home


# --- links in mails ---


@accounts.post("/account/confirm")
async def confirm(body: Link, x: X):
    note = x.passport.read_note(body.token, "confirm")
    if not note:
        raise NotAllowed("This link is too old. Sign in and ask for a new one.")
    return show_account(await x.people.confirm(UUID(note["sub"]), note["email"]))


@accounts.post("/account/confirm/again", status_code=202)
async def confirm_again(x: X, who: Me, request: Request):
    await slow_down(x, request, "confirm", str(who.id), 3)
    if not who.confirmed:
        await x.people.ask("mail:confirm", who.id)
    return {}


@accounts.post("/account/forgot", status_code=202)
async def forgot(body: Address, x: X, request: Request):
    """The answer is the same whether the address is known or not."""
    if not x.settings.mail:
        raise NotAllowed("This Sherlost cannot send mail yet. Please ask the person who runs it.")
    await slow_down(x, request, "forgot", body.email, 3)
    await x.people.forgot(body.email)
    return {}


@accounts.post("/account/reset")
async def reset(body: Reset, x: X, door: Doorway, response: Response):
    note = x.passport.read_note(body.token, "reset")
    if not note:
        raise NotAllowed("This link is too old. Ask for a new one.")
    who = await x.people.new_password(UUID(note["sub"]), body.password, era=note["era"], by_mail=True)
    let_in(x, door, response, who)
    return show_account(who)


# --- my account ---


@accounts.patch("/account")
async def change(body: Profile, x: X, who: Own):
    return show_account(await x.people.change(who.id, body.name, body.mails))


@accounts.put("/account/password")
async def password(body: NewPassword, x: X, who: Own, door: Doorway, request: Request, response: Response):
    await slow_down(x, request, "password", str(who.id), 10)
    changed = await x.people.new_password(who.id, body.password, old=body.old)
    let_in(x, door, response, changed)
    return show_account(changed)


@accounts.post("/account/sign-out-everywhere")
async def sign_out_everywhere(x: X, who: Own, response: Response):
    await x.people.sign_out_everywhere(who.id)
    response.delete_cookie(COOKIE)
    return {}


@accounts.get("/account/copy")
async def copy(x: X, who: Me):
    """Everything we know about you, as a file."""
    lost, found, claims = [], [], []
    for shard in range(len(x.db.writers)):
        lost += await x.store.reports_of(shard, str(who.id))
        found += await x.store.items_of(shard, str(who.id))
        claims += await x.store.claims_of(shard, str(who.id))
    places = {id: await x.store.org(id) for id in {t.org for t in (*lost, *found, *claims)}}
    facts = {
        "account": show_account(who) | {"works_at": who.roles},
        "lost": [show_report(r, places[r.org]) | {"where": r.org} for r in lost], "found": [show_item(i, places[i.org], who.at(places[i.org])) | {"where": i.org} for i in found],
        "claims": [{"where": c.org, "item": str(c.item), "answer": c.answer, "status": c.status, "made_at": c.made_at.isoformat()} for c in claims],
    }
    return Response(json.dumps(facts, indent=2, ensure_ascii=False), media_type="application/json", headers={"content-disposition": 'attachment; filename="sherlost.json"'})


@accounts.delete("/account")
async def leave(body: SignIn, x: X, who: Own, response: Response):
    """Asks for the address once more, because this cannot be undone. With a password, for the password too."""
    if body.email.strip().lower() != who.email:
        raise NotAllowed("Type your own e-mail address to delete your account.")
    if who.has_password and await x.people.by_password(who.email, body.password) is None:
        raise NotAllowed("The password is not right.")
    await x.people.leave(who.id)
    response.delete_cookie(COOKIE)
    return {}
