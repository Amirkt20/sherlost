"""All SQL. Each method is one step of the business, in one transaction, on the shard of its organisation."""
from __future__ import annotations

import logging
from dataclasses import asdict, fields
from datetime import datetime
from uuid import UUID

import asyncpg

from ..core.ids import first_id, new_id, pickup_code
from ..core.rules import answer_fits, needs_desk
from ..core.things import (
    Claim,
    ClaimStatus,
    Item,
    ItemStatus,
    NotAllowed,
    NotFound,
    Org,
    Person,
    Report,
)
from .database import Database
from .line import Line

log = logging.getLogger("sherlost.store")


def _make(kind, row):
    return kind(**{f.name: row[f.name] for f in fields(kind)})


class Store:
    def __init__(self, db: Database, line: Line):
        self.db, self.line = db, line

    # --- places: read on every request, so all copies share a memory of them ---

    async def org(self, id: str, fresh=False) -> Org:
        known = None if fresh else await self.line.recall(f"org:{id}")
        if known:
            return Org(**known)
        org = next(iter(await self.pick_orgs("WHERE id=$1", id)), None)
        if org is None:
            raise NotFound("This place does not exist.")
        await self.line.keep(f"org:{id}", asdict(org))
        return org

    async def pick_orgs(self, which: str, *args) -> list[Org]:
        return [_make(Org, r) for r in await self.db.shard(0).fetch(f"SELECT * FROM orgs {which}", *args)]

    async def save_org(self, org: Org):
        await self.db.shard(0).execute(
            """INSERT INTO orgs (id, name, shard, tell_from, show_from, self_service, keep_days, places, desk, hours, domains) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
               ON CONFLICT (id) DO UPDATE SET name=$2, tell_from=$4, show_from=$5, self_service=$6, keep_days=$7, places=$8, desk=$9, hours=$10, domains=$11""",
            org.id, org.name, org.shard, org.tell_from, org.show_from, org.self_service, org.keep_days, org.places, org.desk, org.hours, org.domains,
        )
        await self.line.drop(f"org:{org.id}")

    # --- work for the queue ---

    @staticmethod
    async def post(tx: asyncpg.Connection, topic: str, **body):
        await tx.execute("INSERT INTO outbox (topic, body) VALUES ($1, $2)", topic, body)

    async def relay(self, shard: int) -> int:
        """Moves waiting work to the queue. If the queue is down, everything stays in the table for the next try."""
        async with self.db.change(shard) as tx:
            rows = await tx.fetch("SELECT id, topic, body FROM outbox ORDER BY id LIMIT 200 FOR UPDATE SKIP LOCKED")
            for r in rows:
                await self.line.add(r["topic"], r["body"])
            await tx.execute("DELETE FROM outbox WHERE id = ANY($1::bigint[])", [r["id"] for r in rows])
        return len(rows)

    async def push(self, shard: int):
        try:
            await self.relay(shard)
        except Exception as error:
            log.warning("the queue is not reachable, the work waits in the outbox: %s", error)

    # --- items ---

    async def add_item(self, org: Org, item: Item) -> bool:
        """False when this id is already there: the same upload was sent twice."""
        async with self.db.change(org.shard) as tx:
            made = await tx.execute(
                """INSERT INTO items (id, org, status, place, found_at, finder, finder_name, photo, note)
                   VALUES ($1,$2,'looking',$3,$4,$5,$6,$7,$8) ON CONFLICT (id) DO NOTHING""",
                item.id, org.id, item.place, item.found_at, item.finder, item.finder_name, item.photo, item.note,
            )
            if made.endswith(" 0"):
                return False
            await self.post(tx, "look:item", org=org.id, id=str(item.id))
            await self._note(tx, org, item.id, item.finder_name, "handed it in")
        await self.push(org.shard)
        return True

    async def item(self, org: Org, id: UUID) -> Item:
        row = await self.db.shard(org.shard).fetchrow("SELECT * FROM items WHERE id=$1 AND org=$2", id, org.id)
        if not row:
            raise NotFound("This item does not exist.")
        return _make(Item, row)

    async def items(self, org: Org, ids: list[UUID]) -> dict[UUID, Item]:
        rows = await self.db.shard(org.shard).fetch("SELECT * FROM items WHERE id = ANY($1::uuid[]) AND org=$2", ids, org.id)
        return {r["id"]: _make(Item, r) for r in rows}

    async def shelf(self, org: Org, before: UUID | None, kind: str | None, most: int, everything=False) -> list[Item]:
        """Newest first. The next page starts after the last id, so page 1000 costs the same as page 1."""
        rows = await self.db.copy_of(org.shard).fetch(
            f"""SELECT * FROM items WHERE org=$1 {"" if everything else "AND status = 'on_shelf'"}
                AND ($2::uuid IS NULL OR id < $2) AND ($3::text IS NULL OR kind = $3) ORDER BY id DESC LIMIT $4""",
            org.id, before, kind, most,
        )
        return [_make(Item, r) for r in rows]

    async def shelf_facts(self, org: Org) -> dict:
        rows = await self.db.copy_of(org.shard).fetch(
            "SELECT kind, count(*) AS n FROM items WHERE org=$1 AND status='on_shelf' GROUP BY kind ORDER BY n DESC", org.id)
        return {"total": sum(r["n"] for r in rows), "kinds": [{"kind": r["kind"], "count": r["n"]} for r in rows if r["kind"]]}

    async def found_by(self, org: Org, person: Person, most=30) -> list[Item]:
        rows = await self.db.shard(org.shard).fetch(
            "SELECT * FROM items WHERE finder=$1 AND org=$2 ORDER BY id DESC LIMIT $3", person.id, org.id, most)
        return [_make(Item, r) for r in rows]

    async def item_seen(self, org: Org, id: UUID, *, photo: str, kind: str, colours, words, size, private: bool):
        await self.db.shard(org.shard).execute(
            """UPDATE items SET status = CASE WHEN status='looking' THEN 'on_shelf' ELSE status END,
               photo=$2, kind=$3, colours=$4, words=$5, size=$6, private=$7, changed_at=now() WHERE id=$1""",
            id, photo, kind, colours, words, size, private,
        )

    async def item_unreadable(self, org: Org, id: UUID):
        await self.db.shard(org.shard).execute("UPDATE items SET status='unreadable', changed_at=now() WHERE id=$1 AND status='looking'", id)

    async def correct_item(self, org: Org, id: UUID, who: str, kind: str, colours: list[str], private: bool):
        async with self.db.change(org.shard) as tx:
            await tx.execute("UPDATE items SET kind=$2, colours=$3, private=$4, changed_at=now() WHERE id=$1", id, kind, colours, private)
            await self._note(tx, org, id, who, f"corrected to {kind}")

    # --- reports of lost things ---

    async def add_report(self, org: Org, r: Report) -> bool:
        async with self.db.change(org.shard) as tx:
            made = await tx.execute(
                """INSERT INTO reports (id, org, status, place, lost_at, owner, owner_name, describe, photos)
                   VALUES ($1,$2,'open',$3,$4,$5,$6,$7,$8) ON CONFLICT (id) DO NOTHING""",
                r.id, org.id, r.place, r.lost_at, r.owner, r.owner_name, r.describe, r.photos,
            )
            if made.endswith(" 0"):
                return False
            await self.post(tx, "look:report", org=org.id, id=str(r.id))
        await self.push(org.shard)
        return True

    async def report(self, org: Org, id: UUID) -> Report:
        row = await self.db.shard(org.shard).fetchrow("SELECT * FROM reports WHERE id=$1 AND org=$2", id, org.id)
        if not row:
            raise NotFound("This report does not exist.")
        return _make(Report, row)

    async def reports(self, org: Org, ids: list[UUID]) -> dict[UUID, Report]:
        rows = await self.db.shard(org.shard).fetch("SELECT * FROM reports WHERE id = ANY($1::uuid[]) AND org=$2", ids, org.id)
        return {r["id"]: _make(Report, r) for r in rows}

    async def lost_by(self, org: Org, person: Person, most=30) -> list[Report]:
        rows = await self.db.shard(org.shard).fetch(
            "SELECT * FROM reports WHERE owner=$1 AND org=$2 ORDER BY id DESC LIMIT $3", person.id, org.id, most)
        return [_make(Report, r) for r in rows]

    async def report_seen(self, org: Org, id: UUID, *, photos: list[dict], kind, colours, words):
        await self.db.shard(org.shard).execute(
            "UPDATE reports SET photos=$2, kind=$3, colours=$4, words=$5, changed_at=now() WHERE id=$1", id, photos, kind, colours, words)

    async def report_ready(self, org: Org, id: UUID):
        """The first answer is there, so the screen can stop saying that we are looking."""
        await self.db.shard(org.shard).execute("UPDATE reports SET seen=true WHERE id=$1", id)

    async def close_report(self, org: Org, id: UUID):
        async with self.db.change(org.shard) as tx:
            await tx.execute("UPDATE reports SET status='closed', changed_at=now() WHERE id=$1", id)
            await self.post(tx, "look:forget", org=org.id, ids=[str(id)])
        await self.push(org.shard)

    # --- matches ---

    async def save_match(self, org: Org, item: UUID, report: UUID, owner: str, m: dict) -> bool:
        """Saves or improves a match. True when the owner should hear about it for the first time."""
        async with self.db.change(org.shard) as tx:
            row = await tx.fetchrow(
                """WITH old AS (SELECT sure FROM matches WHERE item=$1 AND report=$2)
                   INSERT INTO matches (item, report, org, sure, verdict, look, details, lines, photo, reasons) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                   ON CONFLICT (item, report) DO UPDATE SET sure=$4, verdict=$5, look=$6, details=$7, lines=$8, photo=$9, reasons=$10
                   RETURNING NOT refused AND sure >= 0.4 AND COALESCE((SELECT sure FROM old), 0) < 0.4 AS news""",
                item, report, org.id, m["sure"], m["verdict"], m["look"], m["details"], m["lines"], m["photo"], m["reasons"],
            )
            if row["news"]:
                await self.post(tx, "mail:match", org=org.id, person=owner, item=str(item), report=str(report))
        if row["news"]:
            await self.push(org.shard)
        return row["news"]

    async def matches_for(self, org: Org, report: UUID, most=12) -> list[dict]:
        rows = await self.db.shard(org.shard).fetch(
            """SELECT m.*, i.status FROM matches m JOIN items i ON i.id = m.item
               WHERE m.report=$1 AND m.verdict <> 'drop' AND NOT m.refused AND i.status IN ('on_shelf','reserved','returned')
               ORDER BY m.sure DESC LIMIT $2""", report, most)
        return [dict(r) for r in rows]

    async def best_matches(self, org: Org, reports: list[UUID]) -> dict[UUID, dict]:
        rows = await self.db.shard(org.shard).fetch(
            """SELECT m.report, count(*) AS n, max(m.sure) AS sure, bool_or(m.verdict='tell') AS clear FROM matches m JOIN items i ON i.id=m.item
               WHERE m.report = ANY($1::uuid[]) AND m.verdict <> 'drop' AND NOT m.refused AND i.status IN ('on_shelf','reserved') GROUP BY m.report""", reports)
        return {r["report"]: dict(r) for r in rows}

    async def match(self, org: Org, item: UUID, report: UUID) -> dict | None:
        row = await self.db.shard(org.shard).fetchrow("SELECT * FROM matches WHERE item=$1 AND report=$2", item, report)
        return dict(row) if row else None

    async def refuse_match(self, org: Org, item: UUID, report: UUID):
        await self.db.shard(org.shard).execute("UPDATE matches SET refused=true WHERE item=$1 AND report=$2", item, report)

    # --- claims: the part where two people must never both be right ---

    async def claim(self, org: Org, who: Person, item_id: UUID, report: UUID | None, answer: str) -> Claim:
        async with self.db.change(org.shard) as tx:
            item = await self._lock_item(tx, org, item_id)
            if item.status not in (ItemStatus.SHELF, ItemStatus.RESERVED):
                raise NotAllowed("This item is no longer on the shelf.")
            fits = answer_fits(answer, item.words)
            match = await tx.fetchrow("SELECT sure, reasons FROM matches WHERE item=$1 AND report=$2", item_id, report) if report else None
            sure, shown = (match["sure"], match["reasons"]["words"]) if match else (None, 0)
            clear = item.status == ItemStatus.SHELF and not needs_desk(sure or 0, fits, shown, org)
            id = new_id()
            try:
                async with tx.transaction():
                    await tx.execute(
                        """INSERT INTO claims (id, org, item, report, owner, owner_name, answer, fits, sure, status)
                           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'waiting')""",
                        id, org.id, item_id, report, who.id, who.name, answer, fits, sure,
                    )
            except asyncpg.UniqueViolationError:
                raise NotAllowed("You already claimed this item.") from None
            await self._note(tx, org, item_id, who.name, "claimed it")
            if clear:
                await self._approve(tx, org, item_id, id, who.id, None)
            done = await self._claim(tx, id)
        await self.push(org.shard)
        return done

    async def approve(self, org: Org, desk: Person, id: UUID) -> Claim:
        async with self.db.change(org.shard) as tx:
            claim = await self._lock_claim(tx, org, id)
            if claim.status != ClaimStatus.WAITING:
                raise NotAllowed("Someone already decided on this claim.")
            item = await self._lock_item(tx, org, claim.item, again=True)
            if item.status != ItemStatus.SHELF:
                raise NotAllowed("This item is already promised to someone else.")
            await self._approve(tx, org, claim.item, id, claim.owner, desk)
            done = await self._claim(tx, id)
        await self.push(org.shard)
        return done

    async def _approve(self, tx, org: Org, item: UUID, id: UUID, owner: str, desk: Person | None):
        for _ in range(8):
            try:
                async with tx.transaction():
                    await tx.execute(
                        "UPDATE claims SET status='approved', code=$2, by_desk=$3, decided_by=$4, decided_at=now() WHERE id=$1",
                        id, pickup_code(), desk is not None, desk.id if desk else None,
                    )
                break
            except asyncpg.UniqueViolationError as error:
                if error.constraint_name != "claims_code":  # another claim won: one_owner_per_item
                    raise NotAllowed("This item is already promised to someone else.") from None
        await tx.execute("UPDATE items SET status='reserved', changed_at=now() WHERE id=$1", item)
        await self._note(tx, org, item, desk.name if desk else "Sherlost", "approved the claim")
        await self.post(tx, "mail:approved", org=org.id, person=owner, claim=str(id))

    async def decline(self, org: Org, desk: Person, id: UUID) -> Claim:
        async with self.db.change(org.shard) as tx:
            claim = await self._lock_claim(tx, org, id)
            if claim.status not in (ClaimStatus.WAITING, ClaimStatus.APPROVED):
                raise NotAllowed("This claim is already finished.")
            await tx.execute("UPDATE claims SET status='declined', code=NULL, by_desk=true, decided_by=$2, decided_at=now() WHERE id=$1", id, desk.id)
            if claim.status == ClaimStatus.APPROVED:
                await tx.execute("UPDATE items SET status='on_shelf', changed_at=now() WHERE id=$1", claim.item)
            if claim.report:
                await tx.execute("UPDATE matches SET refused=true WHERE item=$1 AND report=$2", claim.item, claim.report)
            await self._note(tx, org, claim.item, desk.name, "declined a claim")
            await self.post(tx, "mail:declined", org=org.id, person=claim.owner, claim=str(id))
            done = await self._claim(tx, id)
        await self.push(org.shard)
        return done

    async def hand_over(self, org: Org, desk: Person, code: str) -> tuple[Claim, list[str]]:
        """The owner shows the code at the desk. Also returns the other people who were waiting for this item."""
        async with self.db.change(org.shard) as tx:
            id = await tx.fetchval("SELECT id FROM claims WHERE org=$1 AND code=$2 AND status='approved'", org.id, code)
            if not id:
                raise NotFound("No item is waiting for this code.")
            claim = await self._lock_claim(tx, org, id)
            if claim.status != ClaimStatus.APPROVED:
                raise NotAllowed("This code was used a moment ago.")
            await tx.execute("UPDATE claims SET status='returned', done_at=now(), code=NULL WHERE id=$1", id)
            await tx.execute("UPDATE items SET status='returned', changed_at=now() WHERE id=$1", claim.item)
            others = await tx.fetch(
                "UPDATE claims SET status='declined', decided_at=now() WHERE item=$1 AND status='waiting' RETURNING owner", claim.item)
            gone = [str(claim.item)]
            if claim.report:
                await tx.execute("UPDATE reports SET status='closed', changed_at=now() WHERE id=$1", claim.report)
                gone.append(str(claim.report))
            await self.post(tx, "look:forget", org=org.id, ids=gone)
            await self._note(tx, org, claim.item, desk.name, f"handed it to {claim.owner_name}")
            done = await self._claim(tx, id)
        await self.push(org.shard)
        return done, [r["owner"] for r in others]

    async def claims(self, org: Org, *, owner: str | None = None, open_only=False, most=100) -> list[Claim]:
        rows = await self.db.shard(org.shard).fetch(
            f"""SELECT * FROM claims WHERE org=$1 AND ($2::text IS NULL OR owner=$2)
                {"AND status IN ('waiting','approved')" if open_only else ""} ORDER BY id DESC LIMIT $3""", org.id, owner, most)
        return [_make(Claim, r) for r in rows]

    async def get_claim(self, org: Org, id: UUID) -> Claim:
        row = await self.db.shard(org.shard).fetchrow("SELECT * FROM claims WHERE id=$1 AND org=$2", id, org.id)
        if not row:
            raise NotFound("This claim does not exist.")
        return _make(Claim, row)

    @staticmethod
    async def _claim(tx, id: UUID) -> Claim:
        return _make(Claim, await tx.fetchrow("SELECT * FROM claims WHERE id=$1", id))

    async def _lock_item(self, tx, org: Org, id: UUID, again=False) -> Item:
        row = await tx.fetchrow("SELECT * FROM items WHERE id=$1 AND org=$2 FOR UPDATE", id, org.id)
        if not row:
            raise NotFound("This item does not exist.")
        return _make(Item, row)

    async def _lock_claim(self, tx, org: Org, id: UUID) -> Claim:
        """Always the item first and then the claim, so two desks can never wait for each other."""
        item = await tx.fetchval("SELECT item FROM claims WHERE id=$1 AND org=$2", id, org.id)
        if not item:
            raise NotFound("This claim does not exist.")
        await self._lock_item(tx, org, item)
        return _make(Claim, await tx.fetchrow("SELECT * FROM claims WHERE id=$1 FOR UPDATE", id))

    # --- history, numbers, cleaning up ---

    @staticmethod
    async def _note(tx, org: Org, item: UUID, who: str, what: str):
        await tx.execute("INSERT INTO history (org, item, who, what) VALUES ($1,$2,$3,$4)", org.id, item, who, what)

    async def history(self, org: Org, item: UUID) -> list[dict]:
        rows = await self.db.shard(org.shard).fetch("SELECT who, what, at FROM history WHERE item=$1 AND org=$2 ORDER BY id", item, org.id)
        return [dict(r) for r in rows]

    async def numbers(self, org: Org, since: datetime) -> dict:
        db, start = self.db.copy_of(org.shard), first_id(since)
        items = await db.fetchrow(
            """SELECT count(*) AS found, count(*) FILTER (WHERE status='returned') AS returned, count(*) FILTER (WHERE status='on_shelf') AS shelf
               FROM items WHERE org=$1 AND id >= $2 AND status NOT IN ('unreadable','looking')""", org.id, start)
        done = await db.fetchrow(
            """SELECT count(*) AS n, count(*) FILTER (WHERE NOT by_desk) AS alone,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM done_at - made_at)) AS claim_seconds
               FROM claims WHERE org=$1 AND id >= $2 AND status='returned'""", org.id, start)
        return {"found": items["found"], "returned": items["returned"], "shelf": items["shelf"], "handed_over": done["n"],
                "without_desk": done["alone"], "claim_seconds": float(done["claim_seconds"] or 0)}

    async def first_steps(self, org: Org) -> dict | None:
        """How far the manager of a new place has come with trying it out. Nothing for a place that is already in use."""
        done = await self.db.shard(org.shard).fetchrow(
            """SELECT (SELECT count(*) FROM (SELECT 1 FROM items WHERE org=$1 LIMIT 4) few) AS items, EXISTS (SELECT 1 FROM reports WHERE org=$1) AS lost,
                      EXISTS (SELECT 1 FROM claims WHERE org=$1 AND status IN ('approved','returned')) AS claimed,
                      EXISTS (SELECT 1 FROM claims WHERE org=$1 AND status='returned') AS returned""", org.id)
        if done["items"] > 3:
            return None
        return {"found": done["items"] > 0, "lost": done["lost"], "claimed": done["claimed"], "returned": done["returned"]}

    async def out_of_time(self, org: Org, before: datetime, most=200) -> tuple[list[Item], list[Report]]:
        """What nobody collected in time leaves the shelf. Returns everything old that still has photos, also returned things."""
        db, until = self.db.shard(org.shard), first_id(before)
        await db.execute("UPDATE items SET status='expired', changed_at=now() WHERE org=$1 AND status='on_shelf' AND id < $2", org.id, until)
        items = await db.fetch("SELECT * FROM items WHERE org=$1 AND id < $2 AND photo <> '' AND status <> 'reserved' ORDER BY id LIMIT $3", org.id, until, most)
        reports = await db.fetch("SELECT * FROM reports WHERE org=$1 AND id < $2 ORDER BY id LIMIT $3", org.id, until, most)
        return [_make(Item, r) for r in items], [_make(Report, r) for r in reports]

    async def emptied(self, org: Org, items: list[UUID], reports: list[UUID]):
        async with self.db.change(org.shard) as tx:
            await tx.execute("UPDATE items SET photo='', size='{}' WHERE id = ANY($1::uuid[])", items)
            await tx.execute("DELETE FROM reports WHERE id = ANY($1::uuid[])", reports)

    async def reports_of(self, shard: int, person: str) -> list[Report]:
        return [_make(Report, r) for r in await self.db.shard(shard).fetch("SELECT * FROM reports WHERE owner=$1", person)]

    async def items_of(self, shard: int, person: str) -> list[Item]:
        return [_make(Item, r) for r in await self.db.shard(shard).fetch("SELECT * FROM items WHERE finder=$1", person)]

    async def claims_of(self, shard: int, person: str) -> list[Claim]:
        return [_make(Claim, r) for r in await self.db.shard(shard).fetch("SELECT * FROM claims WHERE owner=$1", person)]

    async def forget(self, shard: int, person: str):
        """Somebody deleted their account. What they found stays on the shelf, without their name."""
        async with self.db.change(shard) as tx:
            await tx.execute("DELETE FROM reports WHERE owner=$1", person)
            await tx.execute("UPDATE items SET status='on_shelf' WHERE status='reserved' AND id IN (SELECT item FROM claims WHERE owner=$1 AND status='approved')", person)
            await tx.execute("UPDATE claims SET status='declined', code=NULL, decided_at=now() WHERE owner=$1 AND status IN ('waiting','approved')", person)
            await tx.execute("UPDATE claims SET owner='', owner_name='Someone who left', answer='' WHERE owner=$1", person)
            await tx.execute("UPDATE items SET finder='', finder_name='Someone who left', note='' WHERE finder=$1", person)

    async def some_of(self, shard: int, org: str, most=100) -> tuple[list[Item], list[Report]]:
        db = self.db.shard(shard)
        items = await db.fetch("SELECT * FROM items WHERE org=$1 ORDER BY id LIMIT $2", org, most)
        reports = await db.fetch("SELECT * FROM reports WHERE org=$1 ORDER BY id LIMIT $2", org, most)
        return [_make(Item, r) for r in items], [_make(Report, r) for r in reports]

    async def erase(self, shard: int, org: str, items: list[UUID], reports: list[UUID]):
        async with self.db.change(shard) as tx:
            await tx.execute("DELETE FROM history WHERE item = ANY($1::uuid[])", items)
            await tx.execute("DELETE FROM items WHERE org=$2 AND id = ANY($1::uuid[])", items, org)
            await tx.execute("DELETE FROM reports WHERE org=$2 AND id = ANY($1::uuid[])", reports, org)
