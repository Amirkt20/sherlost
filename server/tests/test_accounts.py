"""Signing up, signing in, mails and leaving, against the real database. Google is a small stand-in that signs like the real one."""
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form
from fastapi.responses import JSONResponse

from conftest import picture

GOOD = "correct horse battery"
KEY, OTHER = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


@pytest.fixture
async def browser(world):
    """A browser: it keeps its cookies, like the real one."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=world.apps[0]), base_url="http://test", headers={"x-sherlost": "1"}) as b:
        yield b


async def sign_up(browser, name, password=GOOD):
    answer = await browser.post("/v1/accounts", json={"name": name.capitalize(), "email": f"{name}@example.org", "password": password})
    assert answer.status_code == 201, answer.text
    return answer.json()


async def test_an_account_from_the_first_minute_to_the_last(world, browser):
    await world.mails()
    assert (await browser.get("/v1/me")).json()["person"] is None
    me = await sign_up(browser, "lena")
    assert me["confirmed"] is False and (await browser.get("/v1/me")).json()["person"]["email"] == "lena@example.org"
    # she can report at once, but claiming asks for a confirmed address
    refused = await browser.post("/v1/places", json={"name": "Lena's gym", "spots": ["Entrance"]})
    assert refused.status_code == 409 and "confirm" in refused.text
    letters = await world.mails()
    link = next(link for m in letters if m["to"] == "lena@example.org" for link in m["links"])
    token = parse_qs(urlsplit(link).query)["token"][0]
    assert urlsplit(link).path == "/confirm" and (await browser.post("/v1/account/confirm", json={"token": token})).json()["confirmed"]
    assert (await browser.patch("/v1/account", json={"name": "Lena  B.", "mails": False})).json()["name"] == "Lena B."
    assert (await browser.delete("/v1/session")).status_code == 200 and (await browser.get("/v1/me")).json()["person"] is None
    assert (await browser.post("/v1/session", json={"email": " LENA@example.org ", "password": GOOD})).status_code == 200
    wrong = await browser.request("DELETE", "/v1/account", json={"email": "lena@example.org", "password": "something else"})
    assert wrong.status_code == 409
    assert (await browser.request("DELETE", "/v1/account", json={"email": "lena@example.org", "password": GOOD})).status_code == 200
    assert (await browser.get("/v1/me")).json()["person"] is None
    assert (await browser.post("/v1/session", json={"email": "lena@example.org", "password": GOOD})).status_code == 409


async def test_a_wrong_password_and_an_unknown_address_look_the_same(world, browser):
    wrong = await browser.post("/v1/session", json={"email": "mila@example.org", "password": "not her password"})
    unknown = await browser.post("/v1/session", json={"email": "nobody@example.org", "password": "not her password"})
    assert wrong.status_code == unknown.status_code == 409 and wrong.json() == unknown.json()


async def test_guessing_stops_after_a_few_tries(world, browser):
    tries = [(await browser.post("/v1/session", json={"email": "guessed@example.org", "password": f"guess number {n}"})).status_code for n in range(12)]
    assert tries[:10] == [409] * 10 and tries[10:] == [429] * 2


@pytest.mark.parametrize("password", ["short", "1234567890", "aaaaaaaaaaaa", "peterselie rules"])
async def test_weak_passwords_are_refused(world, browser, password):
    assert (await browser.post("/v1/accounts", json={"name": "Peter", "email": "peterselie@example.org", "password": password})).status_code == 409


async def test_an_address_has_one_account(world, browser):
    answer = await browser.post("/v1/accounts", json={"name": "Not Mila", "email": "MILA@example.org", "password": GOOD})
    assert answer.status_code == 409 and "already" in answer.text


async def test_the_database_never_sees_a_password(world, browser):
    await sign_up(browser, "secret")
    kept = await world.x.db.shard(0).fetchval("SELECT password FROM people WHERE email='secret@example.org'")
    assert kept.startswith("$argon2id$") and GOOD not in kept


async def test_a_new_password_signs_out_every_other_device(world, browser):
    await sign_up(browser, "otto")
    phone = dict(browser.cookies)
    await world.mails()
    assert (await browser.post("/v1/account/forgot", json={"email": "otto@example.org"})).status_code == 202
    assert (await browser.post("/v1/account/forgot", json={"email": "nobody@example.org"})).status_code == 202  # the same answer
    mails = await world.mails()
    assert [m["to"] for m in mails] == ["otto@example.org"]
    token = parse_qs(urlsplit(mails[0]["links"][0]).query)["token"][0]
    assert (await browser.post("/v1/account/confirm", json={"token": token})).status_code == 409  # a link does one thing only
    assert (await browser.post("/v1/account/reset", json={"token": token, "password": "a completely new one"})).status_code == 200
    assert (await browser.post("/v1/account/reset", json={"token": token, "password": "and yet another one"})).status_code == 409  # and only once
    assert (await browser.get("/v1/me")).json()["person"]["name"] == "Otto"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=world.apps[1]), base_url="http://test", cookies=phone) as old:
        assert (await old.get("/v1/me")).json()["person"] is None


async def test_a_change_in_one_copy_counts_in_every_copy_at_once(world, browser):
    await sign_up(browser, "nora")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=world.apps[1]), base_url="http://test", cookies=dict(browser.cookies), headers={"x-sherlost": "1"}) as other:
        assert (await other.get("/v1/me")).json()["person"]["name"] == "Nora"  # now the second copy knows her too
        await browser.patch("/v1/account", json={"name": "Nora Blue", "mails": True})
        assert (await other.get("/v1/me")).json()["person"]["name"] == "Nora Blue"
        world.people["nora"] = await world.x.people.by_password("nora@example.org", GOOD)
        await world.x.people.confirm(world.people["nora"].id, "nora@example.org")
        made = (await browser.post("/v1/places", json={"name": "Nora's Bakery", "desk": "Counter", "spots": ["Shop"]})).json()
        assert (await other.get(f"/v1/places/{made['id']}")).json()["role"] == "manager"


async def test_a_request_from_another_website_is_refused(world, browser):
    await sign_up(browser, "vera")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=world.apps[0]), base_url="http://test", cookies=dict(browser.cookies)) as evil:
        assert (await evil.patch("/v1/account", json={"name": "Hacked", "mails": True})).status_code == 403


async def test_mails_go_to_the_owner_and_only_with_news(world):
    await world.mails()
    item = await world.hand_in(picture("lamp", "green", "LUMI"))
    report = await world.lose(picture("lamp", "green", "LUMI"))
    await world.work()
    first = await world.mails()
    assert [m["to"] for m in first] == ["mila@example.org"] and "green lamp" in first[0]["text"] and "LUMI" not in first[0]["text"]
    assert first[0]["links"][0].endswith(f"/at/riverside/lost/{report}")
    claim = (await world.call("mila", "POST", "/v1/riverside/claims", json={"item": item, "report": report, "answer": "lumi"})).json()
    second = await world.mails()
    assert len(second) == 1 and f"{claim['code'][:3]} {claim['code'][3:]}" in second[0]["text"]


async def test_leaving_takes_everything_personal_along(world, browser):
    await sign_up(browser, "tom")
    world.people["tom"] = await world.x.people.by_password("tom@example.org", GOOD)
    item, report = await world.hand_in(picture("anchor", "blue"), who="tom"), await world.lose(picture("bell", "yellow"), who="tom")
    await world.work()
    everything = json.loads((await browser.get("/v1/account/copy")).text)
    assert [i["id"] for i in everything["found"]] == [item] and [r["id"] for r in everything["lost"]] == [report]
    assert (await browser.request("DELETE", "/v1/account", json={"email": "tom@example.org", "password": GOOD})).status_code == 200
    await world.work()
    assert not [k for k in world.photos.files if report in k]
    left = (await world.call("joris", "GET", f"/v1/riverside/items/{item}")).json()
    assert left["status"] == "on_shelf" and left["finder"] == "Someone who left"


# --- Google ---


def google(world, **says):
    """What Google publishes and answers. `says` changes the signed statement, to see whether we notice."""
    app, facts, codes = FastAPI(), {"kid": "key-1", "key": KEY} | says.pop("signs_with", {}), {}

    @app.get("/.well-known/openid-configuration")
    async def about():
        home = "https://accounts.google.com"
        return {"issuer": home, "authorization_endpoint": f"{home}/o/oauth2/v2/auth", "token_endpoint": f"{home}/token", "jwks_uri": f"{home}/keys"}

    @app.get("/keys")
    async def keys():
        return {"keys": [json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "key-1", "use": "sig", "alg": "RS256"}]}

    @app.post("/token")
    async def token(code: str = Form(), client_secret: str = Form(), code_verifier: str = Form(), redirect_uri: str = Form()):
        asked = codes[code]
        proof = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")
        if client_secret != "hush" or proof != asked["code_challenge"] or redirect_uri != asked["redirect_uri"]:
            return JSONResponse({"error": "invalid_grant"}, 400)
        now = int(time.time())
        claims = {"iss": "https://accounts.google.com", "aud": "sherlost-client", "sub": "1001", "email": "gina@example.org", "email_verified": True, "name": "Gina",
                  "nonce": asked["nonce"], "iat": now, "exp": now + 600} | says
        return {"id_token": jwt.encode(claims, facts["key"], "RS256", headers={"kid": facts["kid"]})}

    async def through(browser, then="/at/riverside"):
        for x in (a.state.x for a in world.apps):
            x.signin.http, x.signin._facts, x.signin._keys = httpx.AsyncClient(transport=httpx.ASGITransport(app=app)), {}, {}
        away = await browser.get("/v1/signin/google", params={"then": then})
        asked = {k: v[0] for k, v in parse_qs(urlsplit(away.headers["location"]).query).items()}
        codes["the-code"] = asked
        return await browser.get("/v1/signin/google/back", params={"code": "the-code", "state": asked["state"]}), asked
    return through


async def test_coming_in_with_google(world, browser):
    home, asked = await google(world)(browser)
    assert home.status_code == 303 and home.headers["location"] == "/at/riverside" and asked["redirect_uri"] == "http://test/v1/signin/google/back"
    me = (await browser.get("/v1/me")).json()["person"]
    assert me["email"] == "gina@example.org" and me["confirmed"] and not me["has_password"]
    await browser.delete("/v1/session")
    await google(world, email="gina.new@example.org")(browser)  # she changed her address at Google; it is still her
    assert (await browser.get("/v1/me")).json()["person"]["id"] == me["id"]


async def test_google_finds_the_account_that_is_already_there(world, browser):
    await google(world, sub="2002", email="sam@example.org", name="Somebody")(browser)
    me = (await browser.get("/v1/me")).json()["person"]
    assert me["id"] == str(world.people["sam"].id) and me["has_password"]


async def test_nobody_can_prepare_an_account_for_somebody_else(world, browser):
    """An attacker signs up with the address of a victim and waits. When the victim comes in with Google, that password must be gone."""
    await sign_up(browser, "victim")
    trap = dict(browser.cookies)
    browser.cookies.clear()
    await google(world, sub="3003", email="victim@example.org")(browser)
    assert (await browser.get("/v1/me")).json()["person"]["confirmed"]
    browser.cookies.clear()
    assert (await browser.post("/v1/session", json={"email": "victim@example.org", "password": GOOD})).status_code == 409
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=world.apps[1]), base_url="http://test", cookies=trap) as attacker:
        assert (await attacker.get("/v1/me")).json()["person"] is None


@pytest.mark.parametrize("lie", [
    {"aud": "another-app"}, {"iss": "https://evil.example"}, {"exp": int(time.time()) - 600}, {"nonce": "old"}, {"email_verified": False}, {"email": None},
    {"signs_with": {"key": OTHER}}, {"signs_with": {"kid": "unknown"}},
])
async def test_a_false_statement_lets_nobody_in(world, browser, lie):
    home, _ = await google(world, **{"sub": "6666", "email": "liar@example.org", **lie})(browser)
    assert home.headers["location"].startswith("/signin?problem=")
    assert (await browser.get("/v1/me")).json()["person"] is None


async def test_the_way_back_only_works_in_the_same_browser(world, browser):
    through = google(world)
    _, asked = await through(browser)
    browser.cookies.clear()
    again = await browser.get("/v1/signin/google/back", params={"code": "the-code", "state": asked["state"]})
    assert again.headers["location"].startswith("/signin?problem=") and (await browser.get("/v1/me")).json()["person"] is None


@pytest.mark.parametrize("then", ["https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)"])
async def test_signing_in_never_leads_to_another_website(world, browser, then):
    home, _ = await google(world)(browser, then)
    assert home.headers["location"] == "/"


async def test_the_demo_accounts_belong_to_everybody_and_leave_with_the_demo(world, browser):
    from dataclasses import replace

    from sherlost.core.things import Org, Role
    from sherlost.core.visitors import PASSWORD, PEOPLE
    from sherlost.demo import clear

    ada, joris = PEOPLE[3], PEOPLE[2]
    who = [await world.x.people.join(p["name"], p["email"], PASSWORD, confirmed=True) for p in (ada, joris)]
    for place in ("demo-station", "demo-museum"):
        await world.x.store.save_org(Org(place, place, 0, 0.8, 0.12, True, 90, []))
        for person in who:
            await world.x.people.appoint(place, person.id, Role.MANAGER)
    await world.x.people.appoint("demo-museum", world.people["kees"].id, Role.MANAGER)
    me = {"email": ada["email"], "password": PASSWORD}
    assert (await browser.post("/v1/session", json=me)).status_code == 200
    for method, path, body in (("PUT", "/v1/account/password", {"old": PASSWORD, "password": GOOD}), ("PATCH", "/v1/account", {"name": "Somebody", "mails": False}),
                               ("DELETE", "/v1/account", me), ("POST", "/v1/account/sign-out-everywhere", None), ("DELETE", "/v1/demo-station/place", {"name": "demo-station"})):
        refused = await browser.request(method, path, json=body)
        assert refused.status_code == 409 and "shares" in refused.text, path
    # from here on the demo is off
    settings = world.x.settings
    try:
        world.x.settings = replace(settings, demo=False)
        assert (await browser.post("/v1/session", json=me)).status_code == 409 and (await browser.get("/v1/me")).json()["demo"] is None
    finally:
        world.x.settings = settings
    await clear(world.x.people, world.x.store, ["demo-station", "demo-museum"])
    assert (await browser.get("/v1/me")).json()["person"] is None
    assert (await browser.get("/v1/places/demo-station")).status_code == 404 and (await browser.get("/v1/places/demo-museum")).status_code == 200
    assert [s["email"] for s in await world.x.people.staff(await world.x.store.org("demo-museum"))] == ["kees@example.org"]
    await world.work()


async def test_a_shared_laptop_answers_at_two_addresses(world, browser):
    """Phones come in through the public address, and the owner of the laptop still uses localhost."""
    from dataclasses import replace

    from sherlost.infra.signin import Provider

    settings, providers = world.x.settings, world.x.signin.providers
    here, away = {"host": "localhost:8080"}, {"host": "some-words.trycloudflare.com"}
    try:
        world.x.settings = replace(settings, url="https://some-words.trycloudflare.com")
        world.x.signin.providers = {"google": Provider("google", "Google", "https://accounts.google.com", "id", "secret")}
        new = {"name": "Phone", "email": "phone@example.org", "password": GOOD}
        cookie = (await browser.post("/v1/accounts", json=new, headers=away)).headers["set-cookie"]
        assert "Secure" in cookie
        cookie = (await browser.post("/v1/session", json={"email": new["email"], "password": GOOD}, headers=here)).headers["set-cookie"]
        assert "Secure" not in cookie  # Safari would throw it away, because localhost has no https
        away, here = (await browser.get("/v1/me", headers=away)).json(), (await browser.get("/v1/me", headers=here)).json()
        assert away["borrowed"] and away["url"] == here["url"] == "https://some-words.trycloudflare.com"
        assert away["providers"] == [] and [p["id"] for p in here["providers"]] == ["google"]  # Google does not know the borrowed address
    finally:
        world.x.settings, world.x.signin.providers = settings, providers


def test_a_mail_setting_is_made_from_plain_answers():
    from sherlost.setup import setting

    assert setting("smtp.gmail.com:465", "ada@gmail.com", "abcd efgh\u00a0ijkl mnop") == "smtps://ada%40gmail.com:abcdefghijklmnop@smtp.gmail.com:465"
    assert setting("mail.example.org:587", "ada", "a$b#c/d") == "smtp://ada:a%24b%23c%2Fd@mail.example.org:587"
    assert setting("smtp.example.org", "ada@example.org", "") == "smtps://smtp.example.org:465"
