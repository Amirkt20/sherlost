"""Signing in through somebody we trust, such as Google or a university. The language is OpenID Connect, and it is the same for all of them.

The app never sees the password. It sends people to the provider, and gets back a signed statement of who they are.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

from ..core.things import NotAllowed
from ..settings import Settings
from .passport import Passport

GOOGLE = "https://accounts.google.com"
MINUTES = 10
SORRY = "Signing in did not work. Please try again."


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    issuer: str
    client: str
    secret: str


@dataclass(frozen=True)
class Visitor:
    issuer: str
    subject: str
    email: str
    name: str


class SignIn:
    def __init__(self, s: Settings, http: httpx.AsyncClient, passport: Passport):
        self.http, self.passport = http, passport
        known = [Provider("google", "Google", GOOGLE, s.google_id, s.google_secret), Provider("sso", s.sso_name or "your organisation", s.sso_issuer, s.sso_id, s.sso_secret)]
        self.providers = {p.id: p for p in known if p.issuer and p.client and p.secret}
        self._facts: dict[str, tuple[float, dict]] = {}
        self._keys: dict[str, tuple[float, dict]] = {}

    @staticmethod
    def back(id: str, door: str) -> str:
        """Where the provider sends people back to. It has to know this address beforehand."""
        return f"{door}/v1/signin/{id}/back"

    def _provider(self, id: str) -> Provider:
        if id not in self.providers:
            raise NotAllowed("This way of signing in is not set up.")
        return self.providers[id]

    async def _about(self, p: Provider) -> dict:
        """Where the provider lives. It publishes that itself, at a fixed address."""
        until, facts = self._facts.get(p.id, (0.0, {}))
        if time.monotonic() > until:
            facts = (await self.http.get(f"{p.issuer}/.well-known/openid-configuration")).raise_for_status().json()
            self._facts[p.id] = (time.monotonic() + 3600, facts)
        return facts

    async def start(self, id: str, door: str, then: str) -> tuple[str, str]:
        """The address to send the person to, and a note for their browser that proves later that they started here."""
        p = self._provider(id)
        about = await self._about(p)
        state, nonce, verifier = (secrets.token_urlsafe(24) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        query = urlencode({
            "client_id": p.client, "redirect_uri": self.back(id, door), "response_type": "code", "scope": "openid email profile", "state": state, "nonce": nonce,
            "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account"})
        return f"{about['authorization_endpoint']}?{query}", self.passport.note("signin", MINUTES * 60, provider=id, state=state, nonce=nonce, verifier=verifier, then=then)

    async def finish(self, id: str, door: str, code: str, state: str, note: str) -> tuple[Visitor, str]:
        p, started = self._provider(id), self.passport.read_note(note, "signin")
        if not started or started["provider"] != id or not secrets.compare_digest(started["state"], state):
            raise NotAllowed("This took too long, or it was started in another browser. Please try again.")
        about = await self._about(p)
        answer = await self.http.post(about["token_endpoint"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": self.back(id, door),
            "client_id": p.client, "client_secret": p.secret, "code_verifier": started["verifier"]})
        if answer.status_code != 200:
            raise NotAllowed(SORRY)
        claims = await self._read(p, about, answer.json().get("id_token", ""))
        if not secrets.compare_digest(claims.get("nonce", ""), started["nonce"]):
            raise NotAllowed(SORRY)
        if not claims.get("email") or claims.get("email_verified") not in (True, "true"):
            raise NotAllowed(f"{p.name} did not confirm your e-mail address, so we cannot use it.")
        return Visitor(claims["iss"], claims["sub"], claims["email"], claims.get("name") or ""), started["then"]

    async def _read(self, p: Provider, about: dict, token: str) -> dict:
        try:
            header = jwt.get_unverified_header(token)
            key = await self._key(p, about, header.get("kid", ""))
            must = {"require": ["exp", "iat", "iss", "aud", "sub"]}
            return jwt.decode(token, key, algorithms=["RS256", "ES256"], audience=p.client, issuer=about["issuer"], leeway=30, options=must)
        except (jwt.PyJWTError, KeyError):
            raise NotAllowed(SORRY) from None

    async def _key(self, p: Provider, about: dict, kid: str):
        """The provider changes its keys now and then. An unknown key means: look again, but not more than once a minute."""
        until, keys = self._keys.get(p.id, (0.0, {}))
        if kid not in keys and time.monotonic() > until - 3540 or time.monotonic() > until:
            found = (await self.http.get(about["jwks_uri"])).raise_for_status().json()["keys"]
            keys = {k.get("kid", ""): jwt.PyJWK.from_dict(json.loads(json.dumps(k))).key for k in found if k.get("kty") in ("RSA", "EC")}
            self._keys[p.id] = (time.monotonic() + 3600, keys)
        return keys[kid]
