"""How things look from outside. What somebody may not know is left out here, in one place."""
from __future__ import annotations

from ..core import rules
from ..core.ids import born, tag
from ..core.things import Claim, Item, ItemStatus, Org, Person, Report


def show_item(i: Item, org: Org, who: Person | None) -> dict:
    """Printed words stay hidden: they are how an owner proves that something is theirs."""
    staff = who is not None and who.staff and who.org == i.org  # the desk of another organisation is an ordinary visitor
    own = staff or (who is not None and who.id == i.finder)
    ready = i.status not in (ItemStatus.LOOKING, ItemStatus.UNREADABLE) and bool(i.size)
    out = {
        "id": str(i.id), "tag": tag(i.id), "status": i.status, "kind": i.kind, "colours": i.colours, "place": place(org, i.place),
        "found_at": i.found_at.isoformat(), "handed_in": born(i.id).isoformat(), "size": i.size, "private": i.private,
        "image": None if not ready else f"/v1/{org.id}/items/{i.id}/cut" if own else None if i.private else f"/img/{org.id}/{i.id}.webp",
        "question": rules.question(i.words),
    }
    if own:
        out |= {"note": i.note, "photo": f"/v1/{org.id}/items/{i.id}/photo" if ready else None}
    if staff:
        out |= {"words": i.words, "finder": i.finder_name}
    return out


def show_report(r: Report, org: Org) -> dict:
    return {
        "id": str(r.id), "status": r.status, "seen": r.seen, "kind": r.kind, "colours": r.colours, "describe": r.describe,
        "place": place(org, r.place) if r.place else None, "lost_at": r.lost_at.isoformat(), "made_at": born(r.id).isoformat(), "owner": r.owner_name,
        "photos": [{"image": f"/v1/{org.id}/reports/{r.id}/photos/{n}", "size": p.get("size")} for n, p in enumerate(r.photos)] if r.seen else [],
    }


def show_claim(c: Claim, who: Person) -> dict:
    out = {"id": str(c.id), "item": str(c.item), "report": str(c.report) if c.report else None, "status": c.status, "answer": c.answer,
           "made_at": c.made_at.isoformat(), "by_desk": c.by_desk, "owner": c.owner_name}
    if who.id == c.owner:
        out["code"] = c.code
    if who.staff:
        out |= {"fits": c.fits, "sure": c.sure}
    return out


def show_match(m: dict) -> dict:
    return {"sure": round(m["sure"], 3), "clear": m["verdict"] == "tell", "details": m["details"], "lines": m["lines"], "photo": m["photo"], "reasons": m["reasons"]}


def place(org: Org, id: str) -> str:
    return next((p["name"] for p in org.places if p["id"] == id), id)


def show_org(org: Org) -> dict:
    return {
        "id": org.id, "name": org.name, "places": org.places, "keep_days": org.keep_days, "desk": org.desk, "hours": org.hours, "domains": org.domains,
        "tell_from": round(org.tell_from, 2), "show_from": round(org.show_from, 2), "self_service": org.self_service,
    }
