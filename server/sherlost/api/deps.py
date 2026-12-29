"""What every request can use, and who may do what."""
from __future__ import annotations

import time
from typing import Annotated

import httpx
from fastapi import Depends, Request

from ..core.people import belongs
from ..core.things import Account, NotAllowed, Org, Person, Role
from ..core.visitors import SHARED
from ..infra.database import Database
from ..infra.directory import Directory
from ..infra.line import Line
from ..infra.passport import COOKIE, Passport
from ..infra.photos import Photos
from ..infra.signin import SignIn
from ..infra.store import Store
from ..infra.vectors import Vectors
from ..settings import Settings
from .search import Search


class NotSignedIn(Exception):
    pass


class Busy(Exception):
    pass


class Services:
    def __init__(self, s: Settings):
        self.settings = s
        self.db = Database(s.databases, s.replicas)
        self.line = Line(s.redis, s.copy)
        self.store = Store(self.db, self.line)
        self.photos = Photos(s.s3_url, s.s3_bucket)
        self.vectors = Vectors(s.vectors, s.vectors_key)
        self.http = httpx.AsyncClient(timeout=8)
        self.search = Search(self.http, s.eyes, self.vectors, self.line, self.store)
        self.passport = Passport(s.secret)
        self.people = Directory(self.db, self.store)
        self.signin = SignIn(s, self.http, self.passport)
        self.answered, self.started = 0, time.time()

    async def here(self):
        await self.line.here("api", {"since": self.started, "done": self.answered})


def services(request: Request) -> Services:
    return request.app.state.x


X = Annotated[Services, Depends(services)]


def doorway(request: Request, x: X) -> str:
    """The address through which this visitor came in. While a laptop is shared with phones, its owner still uses localhost."""
    host = request.headers.get("host", "")
    return f"http://{host}" if host.split(":")[0] in ("localhost", "127.0.0.1") else x.settings.url


Doorway = Annotated[str, Depends(doorway)]


async def account(request: Request, x: X) -> Account | None:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.startswith("Bearer ") else request.cookies.get(COOKIE, "")
    session = x.passport.read(token) if token else None
    who = await x.people.account(session.person) if session else None
    if who is None or who.era != session.era:  # signed out everywhere, or a new password
        return None
    request.state.since = session.since
    return who


def me(who: Annotated[Account | None, Depends(account)]) -> Account:
    if who is None:
        raise NotSignedIn()
    return who


def own(who: Annotated[Account, Depends(me)]) -> Account:
    """For changes to the account itself. Everybody shares the accounts of the demo, so those stay as they are."""
    if who.email in SHARED:
        raise NotAllowed("Everybody shares this demo account, so it cannot be changed. Make your own account to try this.")
    return who


async def the_org(org: str, x: X) -> Org:
    return await x.store.org(org)


def member(org: Annotated[Org, Depends(the_org)], who: Annotated[Account, Depends(me)]) -> Person:
    """Every signed-in person can visit every place. What they may do there depends on their role at that place."""
    return who.at(org)


def insider(org: Annotated[Org, Depends(the_org)], who: Annotated[Account, Depends(me)]) -> Person:
    """For looking for lost things and claiming them. Some places only do that for their own people."""
    here = who.at(org)
    if not here.staff and not belongs(org, who.email, who.confirmed):
        raise NotAllowed(f"{org.name} only does this for people with an e-mail address of {' or '.join('@' + d for d in org.domains)}." + (
            "" if who.confirmed else " Confirm your address first."))
    return here


def desk(who: Annotated[Person, Depends(member)]) -> Person:
    if not who.staff:
        raise NotAllowed("Only the desk can do this.")
    return who


def manager(who: Annotated[Person, Depends(member)]) -> Person:
    if who.role != Role.MANAGER:
        raise NotAllowed("Only a manager can do this.")
    return who


def confirmed(who: Annotated[Account, Depends(me)], x: X) -> Account:
    """Only asked when this Sherlost can send mail, because otherwise nobody could ever confirm anything."""
    if x.settings.mail and not who.confirmed:
        raise NotAllowed("Please confirm your e-mail address first. The link is in the mail that we sent you.")
    return who


TheOrg = Annotated[Org, Depends(the_org)]
Guest = Annotated[Account | None, Depends(account)]
Me = Annotated[Account, Depends(me)]
Own = Annotated[Account, Depends(own)]
Confirmed = Annotated[Account, Depends(confirmed)]
Member = Annotated[Person, Depends(member)]
Insider = Annotated[Person, Depends(insider)]
Desk = Annotated[Person, Depends(desk)]
Manager = Annotated[Person, Depends(manager)]
