"""The words of the business: items on the shelf, reports of lost things, matches and claims."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    MEMBER = "member"  # loses things and finds things
    DESK = "desk"  # decides unclear cases and hands things over
    MANAGER = "manager"  # sets the rules and watches the numbers


class ItemStatus(StrEnum):
    LOOKING = "looking"  # a worker still has to look at the photo
    SHELF = "on_shelf"
    RESERVED = "reserved"  # someone may collect it
    RETURNED = "returned"
    EXPIRED = "expired"  # nobody came in time
    UNREADABLE = "unreadable"  # the upload was not a usable photo


class ReportStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class ClaimStatus(StrEnum):
    WAITING = "waiting"
    APPROVED = "approved"
    DECLINED = "declined"
    RETURNED = "returned"


class Verdict(StrEnum):
    TELL = "tell"  # clear enough to tell the owner without anyone checking
    ASK = "ask"  # shown to the owner as a maybe; the desk decides
    DROP = "drop"


@dataclass(frozen=True)
class Person:
    """Somebody at one place. The same account can run one desk and be an ordinary visitor of another."""
    id: str  # a number that never changes, never the e-mail address
    name: str
    org: str
    role: Role

    @property
    def staff(self) -> bool:
        return self.role in (Role.DESK, Role.MANAGER)


@dataclass(frozen=True)
class Account:
    id: UUID
    email: str
    name: str
    confirmed: bool  # the e-mail address is really theirs
    mails: bool  # wants to hear about matches and claims
    era: int  # a token from an older era no longer counts
    has_password: bool
    roles: dict[str, Role]  # the places where they work

    def at(self, org: Org) -> Person:
        return Person(str(self.id), self.name, org.id, self.roles.get(org.id, Role.MEMBER))


@dataclass(frozen=True)
class Org:
    """A place with its own lost property desk."""
    id: str
    name: str
    shard: int
    tell_from: float  # certainty from which the owner is told without a check
    show_from: float  # certainty from which a match is shown at all
    self_service: bool  # a clear match with the right answer needs no decision by the desk
    keep_days: int
    places: list[dict] = field(default_factory=list)  # the spots where things are found, such as the canteen
    desk: str = ""  # where to bring and collect things
    hours: str = ""
    domains: list[str] = field(default_factory=list)  # when filled, only people with these e-mail domains can report and claim


@dataclass(frozen=True)
class Item:
    id: UUID
    org: str
    status: ItemStatus
    place: str
    found_at: datetime
    finder: str
    finder_name: str
    photo: str
    note: str = ""
    kind: str | None = None
    colours: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)  # printed on it; hidden from everyone but the desk
    size: list[int] = field(default_factory=list)  # of the cutout
    private: bool = True  # hidden until the photo has been looked at, and for keys, cards and medicine


@dataclass(frozen=True)
class Report:
    id: UUID
    org: str
    status: ReportStatus
    place: str | None
    lost_at: datetime
    owner: str
    owner_name: str
    describe: str = ""
    kind: str | None = None
    colours: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    photos: list[dict] = field(default_factory=list)
    seen: bool = False


@dataclass(frozen=True)
class Claim:
    id: UUID
    org: str
    item: UUID
    report: UUID | None
    owner: str
    owner_name: str
    answer: str
    fits: bool | None
    sure: float | None
    status: ClaimStatus
    by_desk: bool
    made_at: datetime
    code: str | None = None
    decided_at: datetime | None = None
    done_at: datetime | None = None


class NotAllowed(Exception):
    """The request is fine, but this person or this moment is not. The message is shown to the user."""


class NotFound(Exception):
    pass
