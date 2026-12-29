import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import asyncpg
import pytest

from conftest import picture
from sherlost.core.ids import new_id
from sherlost.infra.line import LINES


async def test_from_lost_to_returned_without_the_desk_deciding_anything(world):
    item = await world.hand_in(picture("flask", "white", "Riverside"))
    report = await world.lose(picture("flask", "white", "Riverside"))
    await world.work()
    seen = (await world.call("mila", "GET", f"/v1/riverside/reports/{report}", copy=1)).json()
    best = seen["matches"][0]
    assert best["item"]["id"] == item and best["clear"]

    claim = (await world.call("mila", "POST", "/v1/riverside/claims", json={"item": item, "report": report, "answer": "riverside"})).json()
    assert claim["status"] == "approved" and len(claim["code"]) == 6 and not claim["by_desk"]
    done = await world.call("joris", "POST", "/v1/riverside/handovers", json={"code": claim["code"]})
    assert done.json()["thing"]["status"] == "returned"
    assert (await world.call("mila", "GET", f"/v1/riverside/reports/{report}")).json()["status"] == "closed"
    await world.work()  # also takes both photos out of the search index
    assert item not in {i["id"] for i in (await world.call("noor", "GET", "/v1/riverside/shelf")).json()["items"]}


async def test_a_wrong_answer_goes_to_the_desk(world):
    item = await world.hand_in(picture("camera", "black", "NIKON"))
    report = await world.lose(picture("camera", "black", "NIKON"))
    await world.work()
    claim = (await world.call("mila", "POST", "/v1/riverside/claims", json={"item": item, "report": report, "answer": "Canon"})).json()
    assert claim["status"] == "waiting" and claim["code"] is None
    waiting = (await world.call("joris", "GET", "/v1/riverside/desk")).json()["waiting"]
    mine = next(c for c in waiting if c["id"] == claim["id"])
    assert mine["fits"] is False and mine["thing"]["words"] == ["NIKON"]
    declined = await world.call("joris", "POST", f"/v1/riverside/claims/{claim['id']}/decline")
    assert declined.json()["status"] == "declined"
    assert (await world.call("mila", "GET", f"/v1/riverside/reports/{report}")).json()["matches"] == []


async def test_the_printed_words_are_never_told_to_others(world):
    item = await world.hand_in(picture("jacket", "blue", "SECRETBRAND"))
    report = await world.lose(picture("jacket", "blue"))
    await world.work()
    answers = [
        await world.call("noor", "GET", "/v1/riverside/shelf"), await world.call("noor", "GET", f"/v1/riverside/items/{item}"),
        await world.call("mila", "GET", f"/v1/riverside/reports/{report}"), await world.call("mila", "GET", f"/v1/riverside/items/{item}"),
        await world.call("mila", "GET", "/v1/riverside/mine"),
        await world.call("mila", "POST", "/v1/riverside/claims", json={"item": item, "report": report, "answer": "no idea"}),
    ]
    assert all(a.status_code < 300 and "SECRETBRAND" not in a.text for a in answers)
    assert "SECRETBRAND" in (await world.call("joris", "GET", f"/v1/riverside/items/{item}")).text


async def test_the_desk_of_another_organisation_is_an_ordinary_visitor(world):
    item = await world.hand_in(picture("violin", "brown", "STRADIVARI"))
    await world.work()
    for path in (f"/v1/riverside/items/{item}", "/v1/riverside/shelf"):
        answer = await world.call("kees", "GET", path)
        assert answer.status_code == 200 and "STRADIVARI" not in answer.text and "Sam" not in answer.text


async def test_the_picture_from_the_shelf_does_not_prove_anything(world):
    """A thief saves our picture, sends it in as his own photo, and guesses the brand. In our picture the words are blurred."""
    item = await world.hand_in(picture("console", "red", "NINTENDO"))
    report = await world.lose(picture("console", "red"))
    await world.work()
    match = (await world.call("mila", "GET", f"/v1/riverside/reports/{report}")).json()["matches"][0]
    assert match["sure"] > 0.9 and match["clear"]
    claim = await world.call("mila", "POST", "/v1/riverside/claims", json={"item": item, "report": report, "answer": "nintendo"})
    assert claim.json()["status"] == "waiting" and claim.json()["code"] is None


async def test_an_id_cannot_be_taken_over(world):
    id, report = new_id(), await world.lose(picture("diary", "pink"))
    await world.hand_in(picture("clock", "white"), id=id)
    form = {"files": {"photo": ("p", picture("brick"), "image/jpeg")}, "data": {"place": "library", "found_at": datetime.now(UTC).isoformat()}}
    assert (await world.call("mila", "PUT", f"/v1/riverside/items/{id}", **form)).status_code == 409
    stolen = await world.call("sam", "PUT", f"/v1/riverside/reports/{report}", data={"lost_at": datetime.now(UTC).isoformat(), "describe": "a pink diary"})
    assert stolen.status_code == 409 and "diary" not in stolen.text
    await world.work()
    assert (await world.call("sam", "GET", f"/v1/riverside/items/{id}")).json()["kind"] == "Clock"


async def test_a_photo_survives_a_worker_that_stops_halfway(world, monkeypatch):
    report = await world.lose(picture("globe", "blue"))
    org, seen = await world.x.store.org("riverside"), world.x.store.report_seen

    async def stop(*_, **__):
        raise ConnectionError("the machine is gone")

    monkeypatch.setattr(world.x.store, "report_seen", stop)
    with pytest.raises(ConnectionError):
        await world.seeing.look_at_report(org, UUID(report))
    monkeypatch.setattr(world.x.store, "report_seen", seen)
    await world.work()  # the job is still in the line, so another worker starts again
    photos = (await world.call("mila", "GET", f"/v1/riverside/reports/{report}")).json()["photos"]
    assert len(photos) == 1 and (await world.call("mila", "GET", photos[0]["image"])).status_code == 200
    assert not [k for k in world.photos.files if report in k and "upload" in k]


async def test_old_things_and_their_photos_disappear(world, monkeypatch):
    item, report = await world.hand_in(picture("kite", "blue")), await world.lose(picture("map", "beige"))
    broken = await world.hand_in(b"this is not a photo at all, but we should not keep it either" * 3)
    await world.work()
    mine = lambda: [k for k in world.photos.files if item in k or report in k or broken in k]  # noqa: E731
    assert len(mine()) == 6
    org, delete = await world.x.store.org("riverside"), world.photos.delete
    await world.seeing.let_go(org, datetime.now(UTC) - timedelta(days=1))
    assert len(mine()) == 6  # still fresh

    async def away(*_):
        raise ConnectionError("the storage is away")

    monkeypatch.setattr(world.photos, "delete", away)
    with pytest.raises(ConnectionError):
        await world.seeing.let_go(org, datetime.now(UTC) + timedelta(minutes=1))
    monkeypatch.setattr(world.photos, "delete", delete)
    await world.seeing.let_go(org, datetime.now(UTC) + timedelta(minutes=1))  # the next round does it after all
    assert mine() == [] and not await world.x.vectors.get(UUID(item), [0])
    gone = (await world.call("sam", "GET", f"/v1/riverside/items/{item}")).json()
    assert gone["status"] == "expired" and gone["image"] is None
    assert (await world.call("mila", "GET", f"/v1/riverside/reports/{report}")).status_code == 404


async def test_nobody_sees_a_picture_of_a_key(world):
    item = await world.hand_in(picture("keys", "grey"))
    await world.work()
    assert (await world.call("noor", "GET", f"/v1/riverside/items/{item}")).json()["image"] is None
    assert (await world.call(None, "GET", f"/img/riverside/{item}.webp")).status_code == 404
    assert (await world.call("mila", "GET", f"/v1/riverside/items/{item}/cut")).status_code == 409
    assert (await world.call("joris", "GET", f"/v1/riverside/items/{item}/cut")).status_code == 200
    # Even the desk cannot switch it on by accident.
    fixed = await world.call("joris", "PATCH", f"/v1/riverside/items/{item}", json={"kind": "Keys", "colours": ["grey"], "private": False})
    assert fixed.json()["private"] is True


async def test_two_desks_approve_two_people_at_the_same_moment(world):
    for n in range(12):
        item = await world.hand_in(picture(f"umbrella{n}", "black"))
        await world.work()
        claims = [(await world.call(who, "POST", "/v1/riverside/claims", json={"item": item, "answer": "it has a scratch"})).json() for who in ("mila", "sam")]
        assert [c["status"] for c in claims] == ["waiting", "waiting"]
        approve = [world.call(who, "POST", f"/v1/riverside/claims/{c['id']}/approve", copy=i) for i, (who, c) in enumerate(zip(("joris", "ada"), claims))]
        both = await asyncio.gather(*approve)
        assert sorted(r.status_code for r in both) == [200, 409]
        await world.x.line.redis.delete(*[k async for k in world.x.line.redis.scan_iter("limit:*")])


async def test_a_code_works_once(world):
    item = await world.hand_in(picture("scarf", "red", "WOOL"))
    report = await world.lose(picture("scarf", "red", "WOOL"))
    await world.work()
    code = (await world.call("mila", "POST", "/v1/riverside/claims", json={"item": item, "report": report, "answer": "wool"})).json()["code"]
    tries = await asyncio.gather(*(world.call("joris", "POST", "/v1/riverside/handovers", copy=i % 2, json={"code": code}) for i in range(6)))
    assert sorted(t.status_code for t in tries)[0] == 200 and sum(t.status_code == 200 for t in tries) == 1


async def test_sending_the_same_form_twice_creates_one_thing(world):
    await world.work()  # finish what the last test left behind
    id = new_id()
    await asyncio.gather(*(world.hand_in(picture("helmet"), id=id) for _ in range(5)))
    assert await world.x.db.shard(0).fetchval("SELECT count(*) FROM items WHERE id=$1", id) == 1
    assert await world.work() == 1  # one look, not five


async def test_the_id_must_be_new(world):
    form = {"files": {"photo": ("p", picture("ball"), "image/jpeg")}, "data": {"place": "library", "found_at": "2026-12-01T10:00:00Z"}}
    r = await world.call("sam", "PUT", "/v1/riverside/items/0198b4a0-0000-7000-8000-000000000000", **form)
    assert r.status_code == 409


async def test_work_waits_in_the_outbox_while_the_queue_is_down(world, monkeypatch):
    async def down(*_):
        raise ConnectionError("queue is down")
    with monkeypatch.context() as m:
        m.setattr(world.x.line, "add", down)
        item = await world.hand_in(picture("book", "green"))
        assert (await world.call("sam", "GET", f"/v1/riverside/items/{item}")).json()["status"] == "looking"
        assert await world.x.db.shard(0).fetchval("SELECT count(*) FROM outbox") == 1
    assert await world.x.store.relay(0) == 1
    await world.work()
    assert (await world.call("sam", "GET", f"/v1/riverside/items/{item}")).json()["status"] == "on_shelf"


async def test_another_worker_finishes_what_a_stopped_worker_started(world):
    item = await world.hand_in(picture("glove", "brown"))
    job = await world.x.line.take(wait_ms=1)
    assert job.body["id"] == item  # this worker now stops and never says that it is done
    other = world.apps[1].state.x.line
    other.me = "other"
    assert await other._rescue(LINES[0], idle_ms=60_000) is None  # too early: it may still be working
    again = await other._rescue(LINES[0], idle_ms=0)
    assert again.body == job.body and again.tries == 2
    await world.seeing.do(again.topic, again.body)
    await other.done(again)
    await world.work()
    assert (await world.call("sam", "GET", f"/v1/riverside/items/{item}")).json()["status"] == "on_shelf"


async def test_a_slow_worker_keeps_its_job_while_it_shows_signs_of_life(world):
    await world.hand_in(picture("boot", "brown"))
    job = await world.x.line.take(wait_ms=1)
    other = world.apps[1].state.x.line
    await asyncio.sleep(0.15)
    await world.x.line.still_busy(job)
    assert await other._rescue(LINES[0], idle_ms=100) is None
    await asyncio.sleep(0.15)
    again = await other._rescue(LINES[0], idle_ms=100)
    assert again.key == job.key and again.tries == 2  # signs of life do not count as tries
    await world.seeing.do(again.topic, again.body)
    await other.done(again)


async def test_a_file_that_is_no_photo(world):
    item = await world.hand_in(b"\xff\xfe" * 100)
    await world.work()
    assert (await world.call("sam", "GET", f"/v1/riverside/items/{item}")).json()["status"] == "unreadable"


async def test_an_item_found_before_the_loss_needs_a_person(world):
    item = await world.hand_in(picture("racket", "pink", "WILSON"), hours=60)
    report = await world.lose(picture("racket", "pink", "WILSON"), hours=2)
    await world.work()
    match = (await world.call("mila", "GET", f"/v1/riverside/reports/{report}")).json()["matches"][0]
    assert match["reasons"]["early"] and not match["clear"]
    claim = await world.call("mila", "POST", "/v1/riverside/claims", json={"item": item, "report": report, "answer": "wilson"})
    assert claim.json()["status"] == "waiting"


async def test_the_owner_hears_it_once(world, monkeypatch):
    told = []

    async def tell(who, what):
        told.append((who, what))
    monkeypatch.setattr(world.x.line, "tell", tell)
    report = await world.lose(picture("drum", "red"))
    await world.work()
    assert not [w for _, w in told if w.get("news")]
    await world.hand_in(picture("drum", "red"))
    await world.work()
    assert [(who, w["report"]) for who, w in told if w.get("news") == "match"] == [(str(world.people["mila"].id), report)]


async def test_every_organisation_stays_on_its_own_shard_and_out_of_sight(world):
    item = await world.hand_in(picture("suitcase", "red"), who="noor", org="station")
    report = await world.lose(picture("suitcase", "red"))  # the same suitcase, but lost at the university
    await world.work()
    assert await world.x.db.shard(1).fetchval("SELECT count(*) FROM items WHERE id=$1", UUID(item)) == 1
    assert await world.x.db.shard(0).fetchval("SELECT count(*) FROM items WHERE org='station'") == 0
    assert (await world.call("mila", "GET", f"/v1/riverside/reports/{report}")).json()["matches"] == []
    assert (await world.call("mila", "GET", f"/v1/riverside/items/{item}")).status_code == 404
    assert (await world.call("mila", "GET", "/v1/station/mine")).json()["lost"] == []  # everybody can visit, but nothing travels along
    assert (await world.call("joris", "GET", "/v1/station/desk")).status_code == 409  # and running one desk says nothing about another


async def test_nobody_looks_around_without_signing_in(world):
    item = await world.hand_in(picture("vase", "green"))
    await world.work()
    for path in ("/v1/riverside/shelf", f"/v1/riverside/items/{item}", "/v1/riverside/mine", "/v1/riverside/desk", "/v1/riverside/numbers", "/v1/riverside/live", "/v1/places"):
        assert (await world.call(None, "GET", path)).status_code == 401, path
    assert (await world.call(None, "GET", "/v1/places/riverside")).json()["waiting"] > 0  # the poster says how much is there, not what


async def test_reports_are_private(world):
    report = await world.lose(picture("ring", "yellow"))
    assert (await world.call("sam", "GET", f"/v1/riverside/reports/{report}")).status_code == 404
    assert (await world.call(None, "GET", f"/v1/riverside/reports/{report}")).status_code == 401
    assert (await world.call("sam", "GET", "/v1/riverside/desk")).status_code == 409
    await world.work()


async def test_looking_up_one_item_reads_one_month(world):
    item = await world.hand_in(picture("toy"))
    await world.work()
    plan = "\n".join(r[0] for r in await world.x.db.shard(0).fetch(f"EXPLAIN SELECT * FROM items WHERE id='{item}'"))
    assert plan.count("items_20") >= 1 and len({line.split("items_20")[1][:5] for line in plan.splitlines() if " on items_20" in line}) == 1


@pytest.mark.parametrize("path", ["/v1/riverside/reports/", "/v1/riverside/items/"])
async def test_other_websites_cannot_send_forms_in_your_name(world, path):
    world.http[0].cookies.set("sherlost", world.as_("mila")["authorization"][7:])
    r = await world.http[0].put(path + str(new_id()), headers={"x-sherlost": ""}, data={"lost_at": "2026-12-01T10:00:00Z", "describe": "a bag"})
    world.http[0].cookies.clear()
    assert r.status_code == 403


async def test_lists_come_from_the_read_only_copy(world):
    db = world.x.store.db
    assert db.copy_of(1) is not db.shard(1)
    with pytest.raises(asyncpg.ReadOnlySQLTransactionError):
        await db.copy_of(1).execute("DELETE FROM items")
    item = await world.hand_in(picture("trumpet", "yellow"), who="noor", org="station")
    await world.work()
    assert item in {i["id"] for i in (await world.call("sam", "GET", "/v1/station/shelf")).json()["items"]}


async def test_searching_goes_on_without_any_worker(world):
    green, black = [await world.hand_in(picture("umbrella", colour)) for colour in ("green", "black")]
    await world.work()
    eyes, world.x.search.eyes = world.x.search.eyes, "http://127.0.0.1:9"  # nobody lives there
    try:
        found = (await world.call("mila", "GET", "/v1/riverside/shelf", params={"say": "my green umbrellas"})).json()
        assert green in [i["id"] for i in found["items"]] and black not in [i["id"] for i in found["items"]] and found["exact"]
        assert (await world.call("mila", "GET", "/v1/riverside/shelf", params={"say": "a yellow submarine"})).json()["items"] == []
    finally:
        world.x.search.eyes = eyes
