"""What happens to a photo after the upload. Runs in the workers, never in the web app.

Every step can be repeated without harm: if a worker stops halfway, another one simply starts the job again.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from uuid import UUID

from ..core import rules
from ..core.things import Item, ItemStatus, Org, Report, ReportStatus
from ..infra.line import Line
from ..infra.photos import Photos
from ..infra.store import Store
from ..infra.vectors import Vectors
from ..vision.photo import NotAPhoto, open_photo, to_jpeg, to_webp

log = logging.getLogger("sherlost.seeing")
SECOND_LOOKS = 3  # only the best few candidates are compared point by point
WORTH_A_LOOK = 0.62
DESCRIPTION = 99  # the place of the written description among a report's photos


class Seeing:
    def __init__(self, store: Store, photos: Photos, vectors: Vectors, line: Line, eyes, think):
        self.store, self.photos, self.vectors, self.line, self.eyes = store, photos, vectors, line, eyes
        self.think = think  # runs heavy calculations beside the event loop

    async def do(self, topic: str, body: dict):
        if topic in ("look:forget", "look:erase"):
            await self.photos.delete(*body.get("keys", []))
            return await self.vectors.remove(*(UUID(i) for i in body["ids"]))
        if topic == "look:leave":
            return await self.forget(body["person"])
        if topic == "look:close":
            return await self.close(body["org"], body["shard"])
        org = await self.store.org(body["org"])
        if topic == "compare:pairs":
            return await self.second_look(org, [(UUID(i), UUID(r)) for i, r in body["pairs"]])
        step = {"look:item": self.look_at_item, "look:report": self.look_at_report}[topic]
        await step(org, UUID(body["id"]))

    async def forget(self, person: str):
        """Somebody deleted their account: their reports go for good, from every shard."""
        for shard in range(len(self.store.db.writers)):
            reports = await self.store.reports_of(shard, person)
            await self.photos.delete(*(p[k] for r in reports for p in r.photos for k in ("key", "cut") if k in p))
            await self.vectors.remove(*(r.id for r in reports))
            await self.store.forget(shard, person)

    async def let_go(self, org: Org, before: datetime):
        """Nobody came in time: the photos and vectors of old items and reports are removed for good.

        The database hears about it last, so when something fails halfway, the next round does it again.
        """
        items, reports = await self.store.out_of_time(org, before)
        if not items and not reports:
            return
        await self._drop_photos(items, reports)
        await self.store.emptied(org, [i.id for i in items], [r.id for r in reports])
        log.info("%s: let go of %s items and %s reports from before %s", org.id, len(items), len(reports), before.date())

    async def close(self, org: str, shard: int):
        """A place closed its lost and found. A hundred at a time, so a big place does not take one long transaction."""
        while True:
            items, reports = await self.store.some_of(shard, org)
            if not items and not reports:
                return
            await self._drop_photos(items, reports)
            await self.store.erase(shard, org, [i.id for i in items], [r.id for r in reports])

    async def _drop_photos(self, items: list[Item], reports: list[Report]):
        for i in items:
            await self.photos.delete(*({i.photo, *(f"{i.org}/items/{i.id}/{name}" for name in ("photo.jpg", "cut.webp", "full.webp"))} - {""}))
        for r in reports:
            await self.photos.delete(*(p[k] for p in r.photos for k in ("key", "cut") if k in p))
        await self.vectors.remove(*(i.id for i in items), *(r.id for r in reports))

    # --- first look: one second per photo ---

    async def look_at_item(self, org: Org, id: UUID):
        item = await self.store.item(org, id)
        if item.status == ItemStatus.UNREADABLE:
            return
        raw = await self.photos.get(item.photo)
        try:
            seen = await self.think(self._look, raw or b"")
        except NotAPhoto as error:
            log.info("item %s is not a photo: %s", id, error)
            await self.store.item_unreadable(org, id)
            return await self.line.tell(item.finder, {"item": str(id)})

        folder = f"{org.id}/items/{id}"
        await asyncio.gather(
            self.photos.put(f"{folder}/photo.jpg", seen["photo"], "image/jpeg"),
            self.photos.put(f"{folder}/cut.webp", seen["blurred"], "image/webp"),
            self.photos.put(f"{folder}/full.webp", seen["cut"], "image/webp"),
            self.vectors.put(org.id, "found", id, {0: seen["sight"].vector}),
        )
        sight = seen["sight"]
        await self.store.item_seen(
            org, id, photo=f"{folder}/photo.jpg", kind=sight.kind, colours=sight.colours, words=sight.text, size=seen["size"], private=sight.private)
        if item.photo != f"{folder}/photo.jpg":
            await self.photos.delete(item.photo)  # the upload may hold the GPS position of the finder
        await self.line.tell(item.finder, {"item": str(id)})
        await self.line.tell(f"desk:{org.id}", {"item": str(id)})
        await self.compare_item(org, id)

    async def look_at_report(self, org: Org, id: UUID):
        report = await self.store.report(org, id)
        photos, vectors, words, kind, colours = [], {}, [], None, []
        for n, photo in enumerate(report.photos):
            raw = await self.photos.get(photo["key"])
            try:
                seen = await self.think(self._look, raw or b"")
            except NotAPhoto:
                continue
            folder = photo["key"].rsplit("/", 1)[0] if "cut" in photo else f"{org.id}/reports/{id}/{n}"
            await asyncio.gather(
                self.photos.put(f"{folder}/photo.jpg", seen["photo"], "image/jpeg"),
                self.photos.put(f"{folder}/cut.webp", seen["cut"], "image/webp"),
            )
            sight = seen["sight"]
            photos.append({"key": f"{folder}/photo.jpg", "cut": f"{folder}/cut.webp", "size": seen["size"]})
            vectors[len(photos) - 1] = sight.vector
            words += [w for w in sight.text if w not in words]
            kind, colours = kind or sight.kind, colours or sight.colours
        if vectors:
            await self.vectors.put(org.id, "lost", id, vectors)
        if rules.readable(report.describe):
            told = await self.think(self.eyes.understand, report.describe)
            await self.vectors.put(org.id, "told", id, {DESCRIPTION: told})
            if not vectors:
                kind = (await self.think(self.eyes.name, told))[0]
        await self.store.report_seen(org, id, photos=photos, kind=kind, colours=colours, words=words)
        await self.photos.delete(*({p["key"] for p in report.photos} - {p["key"] for p in photos}))  # not earlier: a second try needs the uploads
        await self.compare_report(org, id)
        await self.store.report_ready(org, id)
        await self.line.tell(report.owner, {"report": str(id)})

    def _look(self, raw: bytes) -> dict:
        photo = open_photo(raw)
        sight = self.eyes.see(photo)
        cut = self.eyes.cut(photo, sight)
        blurred = self.eyes.cut(photo, sight, hide_words=True) if sight.words else cut
        return {"photo": to_jpeg(photo), "cut": to_webp(cut), "blurred": to_webp(blurred), "size": list(cut.size), "sight": sight}

    def _exhibit(self, raw: bytes):
        return self.eyes.exhibit(open_photo(raw))

    # --- comparing, right after the first look: a cheap search over everything ---

    async def compare_item(self, org: Org, id: UUID):
        """A new thing is on the shelf: did somebody report it?"""
        item = await self.store.item(org, id)
        vector = (await self.vectors.get(id, [0])).get(0)
        if item.status != ItemStatus.SHELF or vector is None:
            return
        seen, told = await asyncio.gather(self.vectors.near(org.id, "lost", vector), self.vectors.near(org.id, "told", vector))
        reports = await self.store.reports(org, [h.id for h in (*seen, *told)])
        pairs: dict[UUID, tuple] = {}
        for hit in (*seen, *told):  # a photo says more than a description, so photos come first
            pairs.setdefault(hit.id, hit)
        await self._judge(org, [(item, reports[i], hit) for i, hit in pairs.items() if i in reports])

    async def compare_report(self, org: Org, id: UUID):
        """Somebody lost something: is it on the shelf?"""
        report = await self.store.report(org, id)
        if report.status != ReportStatus.OPEN:
            return
        vectors = await self.vectors.get(id, [*range(len(report.photos)), DESCRIPTION])
        best: dict[UUID, tuple] = {}
        for n, vector in sorted(vectors.items()):
            for hit in await self.vectors.near(org.id, "found", vector):
                hit = type(hit)(hit.id, n, hit.look)
                old = best.get(hit.id)
                if old is None or (n != DESCRIPTION and hit.look > old.look):
                    best[hit.id] = hit
        items = await self.store.items(org, list(best))
        await self._judge(org, [(items[i], report, hit) for i, hit in best.items() if i in items])

    async def _judge(self, org: Org, pairs: list):
        judged = []
        for item, report, hit in pairs:
            if item.status == ItemStatus.SHELF and report.status == ReportStatus.OPEN:
                clues, reasons = self._clues(item, report, hit)
                judged.append((rules.certainty(clues), item, report, hit, clues, reasons))
        judged.sort(key=lambda j: -j[0])
        for _, item, report, hit, clues, reasons in judged:
            await self._save(org, item, report, hit.look, hit.photo, clues, reasons, [])
        for report in {r.id: r for _, _, r, *_ in judged}.values():
            await self.line.tell(report.owner, {"report": str(report.id)})

        close = [[str(i.id), str(r.id)] for _, i, r, _, clues, _ in judged if not clues.by_text and clues.look >= WORTH_A_LOOK]
        if close:
            await self.line.add("compare:pairs", {"org": org.id, "pairs": close[:SECOND_LOOKS]})

    # --- the second look: slow and precise, so only for the best few, and after the work that people wait for ---

    async def second_look(self, org: Org, pairs: list[tuple[UUID, UUID]]):
        items = await self.store.items(org, [i for i, _ in pairs])
        reports = await self.store.reports(org, [r for _, r in pairs])
        exhibits: dict[str, object] = {}

        async def exhibit(key: str):
            if key not in exhibits:
                raw = await self.photos.get(key)
                exhibits[key] = None if raw is None else await self.think(self._exhibit, raw)
            return exhibits[key]

        for item_id, report_id in pairs:
            item, report, match = items.get(item_id), reports.get(report_id), await self.store.match(org, item_id, report_id)
            if not (item and report and match) or item.status != ItemStatus.SHELF or report.status != ReportStatus.OPEN:
                continue  # somebody was faster
            mine, theirs = await exhibit(report.photos[match["photo"]]["key"]), await exhibit(item.photo)
            if mine is None or theirs is None:
                continue
            lines = await self.think(self.eyes.evidence, mine, theirs)
            why = match["reasons"]
            clues = rules.Clues(match["look"], False, len(lines), why["words"], why["kind"], why["colour"], why["early"])
            await self._save(org, item, report, match["look"], match["photo"], clues, why, lines if len(lines) >= rules.STRONG_DETAILS else [])
            await self.line.tell(report.owner, {"report": str(report.id)})

    async def _save(self, org: Org, item: Item, report: Report, look: float, photo: int, clues: rules.Clues, reasons: dict, lines: list):
        sure = rules.certainty(clues)
        verdict = rules.verdict(sure, org)
        news = await self.store.save_match(org, item.id, report.id, report.owner, {
            "sure": sure, "verdict": verdict, "look": look, "details": clues.details,
            "lines": lines[:: max(1, len(lines) // 60)], "photo": 0 if clues.by_text else photo, "reasons": reasons,
        })
        if news:
            await self.line.tell(report.owner, {"report": str(report.id), "news": "match", "item": str(item.id)})

    @staticmethod
    def _clues(item: Item, report: Report, hit) -> tuple[rules.Clues, dict]:
        by_text = hit.photo == DESCRIPTION
        words = rules.shared(item.words, report.words) if not by_text else []
        same_kind = item.kind == report.kind if item.kind and report.kind else None
        same_colour = bool(set(item.colours) & set(report.colours)) if item.colours and report.colours else None
        early = not rules.could_be(report.lost_at, item.found_at)
        clues = rules.Clues(look=hit.look, by_text=by_text, shared_words=len(words), same_kind=same_kind, same_colour=same_colour, too_early=early)
        return clues, {"words": len(words), "kind": same_kind, "colour": same_colour, "text": by_text, "early": early}
