"""Opening a place, working there together, and places that only serve their own people."""
from uuid import UUID

from conftest import picture
from sherlost.core.people import address, belongs
from sherlost.core.things import Org

MUSEUM = {"name": "Museum of Small Things", "desk": "Cloakroom, ground floor", "hours": "Tuesday to Sunday, 10 to 17", "spots": ["Entrance", "Café", "Hall 1", "Entrance", " "]}


async def test_opening_a_place_and_running_it_together(world):
    made = await world.call("sam", "POST", "/v1/places", json=MUSEUM)
    assert made.status_code == 201 and made.json()["id"] == "museum-of-small-things"
    assert [p["id"] for p in made.json()["places"]] == ["entrance", "cafe", "hall-1"]
    home = "/v1/museum-of-small-things"
    assert (await world.call("sam", "GET", "/v1/places/museum-of-small-things")).json()["role"] == "manager"
    assert (await world.call("mila", "POST", f"{home}/invites", json={"role": "desk"})).status_code == 409  # only the manager invites

    link = (await world.call("sam", "POST", f"{home}/invites", json={"role": "desk"})).json()["link"]
    token = link.rsplit("/", 1)[1]
    assert (await world.call(None, "GET", f"/v1/invites/{token}")).json()["place"]["name"] == "Museum of Small Things"
    assert (await world.call("mila", "POST", f"/v1/invites/{token}")).json() == {"place": "museum-of-small-things"}
    assert (await world.call("noor", "POST", f"/v1/invites/{token}")).status_code == 404  # an invitation works once
    assert token not in str(await world.x.db.shard(0).fetch("SELECT * FROM invites"))  # and the database could not give it away
    assert (await world.call("mila", "GET", f"{home}/desk")).status_code == 200

    team = (await world.call("sam", "GET", f"{home}/staff")).json()["staff"]
    assert [(p["name"], p["role"]) for p in team] == [("Sam", "manager"), ("Mila", "desk")]
    alone = await world.call("sam", "PUT", f"{home}/staff/{world.people['sam'].id}", json={"role": "member"})
    assert alone.status_code == 409 and "at least one manager" in alone.text
    await world.call("sam", "PUT", f"{home}/staff/{world.people['mila'].id}", json={"role": "member"})
    assert (await world.call("mila", "GET", f"{home}/desk")).status_code == 409


async def test_two_places_with_one_name_get_two_addresses(world):
    first, second = [(await world.call("ada", "POST", "/v1/places", json=MUSEUM | {"name": "City Pool"})).json()["id"] for _ in range(2)]
    assert (first, second) == ("city-pool", "city-pool-2")


async def test_spots_can_change_without_losing_what_was_found_there(world):
    home = (await world.call("kees", "POST", "/v1/places", json=MUSEUM | {"name": "Old Library"})).json()["id"]
    item = await world.hand_in(picture("quill", "white"), who="kees", org=home, place="hall-1")
    new = MUSEUM | {"name": "New Library", "spots": ["Hall 1", "Garden"], "domains": []}
    changed = (await world.call("kees", "PATCH", f"/v1/{home}/place", json=new)).json()
    assert changed["name"] == "New Library" and changed["places"] == [{"id": "hall-1", "name": "Hall 1"}, {"id": "garden", "name": "Garden"}]
    assert (await world.call("kees", "GET", f"/v1/{home}/items/{item}")).json()["place"] == "Hall 1"


async def test_a_place_for_its_own_people(world):
    """A university trusts its own accounts. Everybody may hand things in, but only its people can claim."""
    home = (await world.call("joris", "POST", "/v1/places", json=MUSEUM | {"name": "Harbour College"})).json()["id"]
    await world.call("joris", "PATCH", f"/v1/{home}/place", json=MUSEUM | {"name": "Harbour College", "domains": ["@harbour.example", "harbour.example"]})
    assert (await world.call("mila", "GET", f"/v1/places/{home}")).json()["domains"] == ["harbour.example"]
    world.people["ines"] = await world.x.people.join("Ines", "ines@students.harbour.example", "a long enough password", confirmed=True)
    world.people["fake"] = await world.x.people.join("Fake", "fake@harbour.example", "a long enough password")  # says so, but never confirmed it
    ok = lambda who: world.lose(picture("compass", "brown"), who=who, org=home)  # noqa: E731
    assert await ok("ines")
    for who in ("mila", "fake"):
        try:
            await ok(who)
        except AssertionError as refused:
            assert "@harbour.example" in str(refused)
        else:
            raise AssertionError(f"{who} should not be able to do this")
    assert await world.hand_in(picture("compass", "brown"), who="mila", org=home, place="entrance")


async def test_a_new_place_can_be_found_by_its_name(world):
    await world.call("noor", "POST", "/v1/places", json=MUSEUM | {"name": "Zebra 100% Gym"})
    names = lambda r: [p["name"] for p in r.json()["places"]]  # noqa: E731
    assert names(await world.call("mila", "GET", "/v1/places", params={"say": "zebra 100%"})) == ["Zebra 100% Gym"]
    assert "Zebra 100% Gym" not in names(await world.call("mila", "GET", "/v1/places", params={"say": "z%a"}))


def test_addresses_and_domains():
    assert address("Riverside Station") == "riverside-station" and address("Café Ünder") == "cafe-under" and address("Places") == "place-places" and address("東京") == "place"
    college = Org("c", "C", 0, 0.8, 0.12, True, 90, domains=["uni.example"])
    assert belongs(college, "a@uni.example", True) and belongs(college, "a@mail.uni.example", True)
    assert not belongs(college, "a@uni.example", False) and not belongs(college, "a@notuni.example", True) and not belongs(college, "a@uni.example.evil.org", True)


async def test_closing_a_place_leaves_nothing_behind(world):
    home = (await world.call("kees", "POST", "/v1/places", json=MUSEUM | {"name": "Summer Festival"})).json()["id"]
    item, report = await world.hand_in(picture("tent", "green"), who="kees", org=home, place="entrance"), await world.lose(picture("drone", "white"), org=home)
    await world.work()
    assert [k for k in world.photos.files if k.startswith(home)]
    assert (await world.call("kees", "DELETE", f"/v1/{home}/place", json={"name": "summer festival"})).status_code == 409
    assert (await world.call("mila", "DELETE", f"/v1/{home}/place", json={"name": "Summer Festival"})).status_code == 409
    assert (await world.call("kees", "DELETE", f"/v1/{home}/place", json={"name": "Summer Festival"})).status_code == 200
    await world.work()
    assert not [k for k in world.photos.files if k.startswith(home)] and not await world.x.vectors.get(UUID(item), [0])
    for db in world.x.db.writers:
        assert not await db.fetchval("SELECT count(*) FROM items WHERE org=$1", home) and not await db.fetchval("SELECT count(*) FROM reports WHERE id=$1", UUID(report))
    assert (await world.call("kees", "GET", f"/v1/places/{home}", copy=1)).status_code == 404


async def test_the_guide_follows_a_new_place_and_leaves_a_busy_one_alone(world):
    home = (await world.call("kees", "POST", "/v1/places", json=MUSEUM | {"name": "First Steps"})).json()["id"]

    async def steps(who="kees"):
        return (await world.call(who, "GET", f"/v1/{home}/first-steps")).json().get("steps", "refused")

    nothing = {"found": False, "lost": False, "claimed": False, "returned": False}
    assert await steps() == nothing and await steps("mila") == "refused"
    item = await world.hand_in(picture("kite", "red", "ACME"), who="kees", org=home, place="entrance")
    assert await steps() == nothing | {"found": True}  # at once, not only after a worker has looked at it
    report = await world.lose(picture("kite", "red", "ACME"), who="kees", org=home)
    await world.work()
    assert await steps() == nothing | {"found": True, "lost": True}
    claim = (await world.call("kees", "POST", f"/v1/{home}/claims", json={"item": item, "report": report, "answer": "acme"})).json()
    assert (await steps())["claimed"] and claim["code"]
    assert (await world.call("kees", "POST", f"/v1/{home}/handovers", json={"code": claim["code"]})).status_code == 200
    assert (await steps())["returned"]
    for n in range(3):
        await world.hand_in(picture(f"thing {n}", "blue"), who="kees", org=home, place="entrance")
    assert await steps() is None
