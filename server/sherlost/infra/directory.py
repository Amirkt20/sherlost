"""People, who works where, and invitations. All of it is on the first shard."""
from __future__ import annotations

import asyncio
import hashlib
import secrets
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from uuid import UUID

import asyncpg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from ..core.ids import new_id
from ..core.people import address, check_password, clean_email, clean_name
from ..core.things import Account, NotAllowed, NotFound, Org, Role
from .database import Database
from .store import Store

ACCOUNT = """SELECT p.id, p.email, p.name, p.confirmed, p.mails, p.era, p.password IS NOT NULL AS has_password,
                    COALESCE((SELECT jsonb_object_agg(s.org, s.role) FROM staff s WHERE s.person = p.id), '{}') AS roles FROM people p """
EXISTS = "There is already an account with this e-mail address. Sign in instead."


def _account(row) -> Account | None:
    return Account(**(dict(row) | {"roles": {org: Role(role) for org, role in row["roles"].items()}})) if row else None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Directory:
    def __init__(self, db: Database, store: Store):
        self.db, self.store = db, store
        self._argon = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
        self._decoy = self._argon.hash(secrets.token_hex(8))
        self._busy = asyncio.Semaphore(4)  # each check takes 19 MB for a moment, so never too many at once

    # --- who is this? asked on every request, so all copies share a memory of it ---

    async def account(self, id: UUID, fresh=False) -> Account | None:
        known = None if fresh else await self.store.line.recall(f"person:{id}")
        if known:
            return _account(known | {"id": UUID(known["id"])})
        account = _account(await self.db.shard(0).fetchrow(ACCOUNT + "WHERE p.id=$1", id))
        if account:
            await self.store.line.keep(f"person:{id}", asdict(account))
        else:
            await self._changed(id)
        return account

    async def _changed(self, id: UUID):
        await self.store.line.drop(f"person:{id}")

    async def _again(self, id: UUID) -> Account:
        account = await self.account(id, fresh=True)
        if account is None:
            raise NotFound("This account does not exist any more.")
        return account

    # --- signing up and signing in ---

    async def _digest(self, password: str) -> str:
        async with self._busy:
            return await asyncio.to_thread(self._argon.hash, password)

    async def _fits(self, digest: str | None, password: str) -> bool:
        def check():
            try:
                return self._argon.verify(digest or self._decoy, password) and digest is not None
            except (VerificationError, InvalidHashError):
                return False
        async with self._busy:  # also calculated for an unknown address, so the time it takes tells nothing
            return await asyncio.to_thread(check)

    async def join(self, name: str, email: str, password: str, confirmed=False) -> Account:
        name, email = clean_name(name), clean_email(email)
        check_password(password, email)
        digest, id = await self._digest(password), new_id()
        try:
            async with self.db.change(0) as tx:
                await tx.execute("INSERT INTO people (id, email, name, password, confirmed) VALUES ($1,$2,$3,$4,$5)", id, email, name, digest, confirmed)
                if not confirmed:
                    await self.store.post(tx, "mail:confirm", person=str(id))
        except asyncpg.UniqueViolationError:
            raise NotAllowed(EXISTS) from None
        await self.store.push(0)
        return await self._again(id)

    async def by_password(self, email: str, password: str) -> Account | None:
        row = await self.db.shard(0).fetchrow("SELECT id, password FROM people WHERE lower(email)=$1", email.strip().lower())
        if not await self._fits(row["password"] if row else None, password):
            return None
        return await self._again(row["id"])

    async def by_provider(self, issuer: str, subject: str, email: str, name: str) -> Account:
        """Somebody comes in through Google or a university, which has already confirmed the address."""
        email = clean_email(email)
        async with self.db.change(0) as tx:
            id = await tx.fetchval("SELECT person FROM logins WHERE issuer=$1 AND subject=$2", issuer, subject)
            if id is None:
                row = await tx.fetchrow("SELECT id, confirmed FROM people WHERE lower(email)=$1 FOR UPDATE", email)
                if row is None:
                    id = new_id()
                    await tx.execute("INSERT INTO people (id, email, name, confirmed) VALUES ($1,$2,$3,true)", id, email, clean_name(name or email.split("@")[0]))
                else:
                    id = row["id"]
                    if not row["confirmed"]:  # anybody could have made this account with a password of their own, so that password goes
                        await tx.execute("UPDATE people SET password=NULL, confirmed=true, era=era+1 WHERE id=$1", id)
                await tx.execute("INSERT INTO logins (issuer, subject, person) VALUES ($1,$2,$3)", issuer, subject, id)
        return await self._again(id)

    # --- looking after an account ---

    async def confirm(self, id: UUID, email: str) -> Account:
        await self.db.shard(0).execute("UPDATE people SET confirmed=true WHERE id=$1 AND email=$2", id, email)
        return await self._again(id)

    async def ask(self, topic: str, id: UUID):
        async with self.db.change(0) as tx:
            await self.store.post(tx, topic, person=str(id))
        await self.store.push(0)

    async def forgot(self, email: str):
        id = await self.db.shard(0).fetchval("SELECT id FROM people WHERE lower(email)=$1", email.strip().lower())
        if id:
            await self.ask("mail:reset", id)

    async def new_password(self, id: UUID, password: str, *, era: int | None = None, old: str | None = None, by_mail=False) -> Account:
        """Every device has to sign in again afterwards. That also makes a link for a new password work only once."""
        account = await self._again(id)
        if era is not None and era != account.era:
            raise NotAllowed("This link was already used. Ask for a new one.")
        if era is None and account.has_password:
            digest = await self.db.shard(0).fetchval("SELECT password FROM people WHERE id=$1", id)
            if not await self._fits(digest, old or ""):
                raise NotAllowed("The old password is not right.")
        check_password(password, account.email)
        digest = await self._digest(password)
        done = await self.db.shard(0).execute(
            "UPDATE people SET password=$2, era=era+1, confirmed=confirmed OR $4 WHERE id=$1 AND era=$3", id, digest, account.era, by_mail)
        if done.endswith(" 0"):
            raise NotAllowed("The password was changed a moment ago.")
        return await self._again(id)

    async def change(self, id: UUID, name: str, mails: bool) -> Account:
        await self.db.shard(0).execute("UPDATE people SET name=$2, mails=$3 WHERE id=$1", id, clean_name(name), mails)
        return await self._again(id)

    async def sign_out_everywhere(self, id: UUID):
        await self.db.shard(0).execute("UPDATE people SET era=era+1 WHERE id=$1", id)
        await self._changed(id)

    async def leave(self, id: UUID):
        """The account goes now. A worker removes the reports and photos, and the name from what stays."""
        async with self.db.change(0) as tx:
            alone = await tx.fetchval(
                """SELECT o.name FROM staff s JOIN orgs o ON o.id = s.org WHERE s.person=$1 AND s.role='manager'
                   AND NOT EXISTS (SELECT 1 FROM staff t WHERE t.org = s.org AND t.role='manager' AND t.person <> $1) LIMIT 1""", id)
            if alone:
                raise NotAllowed(f"You are the only manager of {alone}. Make somebody else manager first.")
            await tx.execute("DELETE FROM people WHERE id=$1", id)
            await self.store.post(tx, "look:leave", person=str(id))
        await self._changed(id)
        await self.store.push(0)

    # --- places ---

    async def places(self, say: str, most=30) -> list[Org]:
        words = "%" + say.strip().lower().replace("\\", "").replace("%", "").replace("_", "\\_") + "%"
        return await self.store.pick_orgs("WHERE lower(name) LIKE $1 ORDER BY name LIMIT $2", words, most)

    async def open_place(self, who: Account, name: str, desk: str, hours: str, spots: list[dict]) -> Org:
        """Anybody can open a lost and found for the place where they work. They become its first manager."""
        name = clean_name(name)
        base, shards = address(name), len(self.db.writers)
        async with self.db.change(0) as tx:
            n = await tx.fetchval("SELECT count(*) FROM orgs")
            for ending in ("", *(f"-{i}" for i in range(2, 30)), f"-{secrets.token_hex(3)}"):
                made = await tx.execute(
                    "INSERT INTO orgs (id, name, shard, desk, hours, places) VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (id) DO NOTHING",
                    base + ending, name, n % shards, desk, hours, spots)
                if made.endswith(" 1"):
                    break
            id = base + ending
            await tx.execute("INSERT INTO staff (org, person, role) VALUES ($1,$2,'manager')", id, who.id)
        await self._again(who.id)
        return await self.store.org(id, fresh=True)

    async def close_place(self, org: Org):
        """The place, its team and its invitations go now. A worker removes everything that was found and lost there."""
        async with self.db.change(0) as tx:
            team = await tx.fetch("DELETE FROM staff WHERE org=$1 RETURNING person", org.id)
            await tx.execute("DELETE FROM orgs WHERE id=$1", org.id)
            await self.store.post(tx, "look:close", org=org.id, shard=org.shard)
        await self.store.line.drop(f"org:{org.id}")
        for r in team:
            await self._changed(r["person"])
        await self.store.push(0)

    # --- the team of a place ---

    async def staff(self, org: Org) -> list[dict]:
        rows = await self.db.shard(0).fetch(
            "SELECT p.id, p.name, p.email, s.role, s.since FROM staff s JOIN people p ON p.id = s.person WHERE s.org=$1 ORDER BY s.role DESC, s.since", org.id)
        return [{"id": str(r["id"]), "name": r["name"], "email": r["email"], "role": r["role"], "since": r["since"].isoformat()} for r in rows]

    async def set_role(self, org: Org, id: UUID, role: Role | None):
        async with self.db.change(0) as tx:
            managers = [r["person"] for r in await tx.fetch("SELECT person FROM staff WHERE org=$1 AND role='manager' FOR UPDATE", org.id)]
            if managers == [id] and role != Role.MANAGER:
                raise NotAllowed("A place needs at least one manager. Make somebody else manager first.")
            if role is None:
                await tx.execute("DELETE FROM staff WHERE org=$1 AND person=$2", org.id, id)
            else:
                await tx.execute("UPDATE staff SET role=$3 WHERE org=$1 AND person=$2", org.id, id, role)
        await self._changed(id)

    async def appoint(self, org: str, id: UUID, role: Role):
        await self.db.shard(0).execute("INSERT INTO staff (org, person, role) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING", org, id, role)

    async def invite(self, org: Org, role: Role, by: str) -> str:
        token = secrets.token_urlsafe(24)
        await self.db.shard(0).execute(
            "INSERT INTO invites (secret, org, role, made_by, until) VALUES ($1,$2,$3,$4,$5)", _hash(token), org.id, role, by, datetime.now(UTC) + timedelta(days=7))
        return token

    async def invitation(self, token: str) -> dict:
        row = await self.db.shard(0).fetchrow(
            "SELECT i.role, i.made_by, o.id, o.name FROM invites i JOIN orgs o ON o.id = i.org WHERE secret=$1 AND used_at IS NULL AND until > now()", _hash(token))
        if not row:
            raise NotFound("This invitation was already used, or it is older than a week. Ask for a new one.")
        return {"place": {"id": row["id"], "name": row["name"]}, "role": row["role"], "from": row["made_by"]}

    async def accept(self, token: str, who: Account) -> dict:
        async with self.db.change(0) as tx:
            row = await tx.fetchrow(
                "UPDATE invites SET used_by=$2, used_at=now() WHERE secret=$1 AND used_at IS NULL AND until > now() RETURNING org, role", _hash(token), who.id)
            if not row:
                raise NotFound("This invitation was already used, or it is older than a week. Ask for a new one.")
            await tx.execute(  # an invitation for the desk never takes away the role of a manager
                """INSERT INTO staff (org, person, role) VALUES ($1,$2,$3) ON CONFLICT (org, person)
                   DO UPDATE SET role = CASE WHEN staff.role='manager' THEN 'manager' ELSE EXCLUDED.role END""", row["org"], who.id, row["role"])
        await self._again(who.id)
        return {"place": row["org"]}
