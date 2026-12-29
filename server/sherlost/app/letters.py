"""The mails that people get, and when. Runs in the workers, so nobody waits for a mail server."""
from __future__ import annotations

import logging
from html import escape
from uuid import UUID

from ..core.ids import tag
from ..core.things import Account, ClaimStatus, NotFound, Org
from ..infra.directory import Directory
from ..infra.line import Line
from ..infra.passport import Passport
from ..infra.post import Post
from ..infra.store import Store

log = logging.getLogger("sherlost.letters")
DAY = 86_400


def named(thing) -> str:
    """green bottle"""
    return f"{thing.colours[0]} {thing.kind.lower()}" if thing.kind and thing.colours else (thing.kind or "thing").lower()


PAGE = """<!doctype html><html lang="en">
<body style="margin:0;padding:28px 16px;background:#eef2fc;color:#151d3b;font:17px/1.55 system-ui,-apple-system,'Segoe UI',sans-serif">
<div style="max-width:520px;margin:0 auto;padding:30px 28px;border-radius:18px;background:#fff">
<p style="margin:0 0 22px;font-size:22px;font-weight:800;color:#2343b8">Sherlost</p>
{body}
<p style="margin:0;color:#59648a;font-size:14px">{foot}</p>
</div></body></html>"""
BUTTON = """<p style="margin:8px 0 24px"><a href="{link}" style="display:inline-block;padding:13px 24px;border-radius:10px;
background:#2343b8;color:#fff;font-weight:700;text-decoration:none">{text}</a></p>"""


def page(lines: list[str], button: tuple[str, str], foot: str, code: str = "") -> tuple[str, str]:
    """The same letter twice: as plain text, and as a simple page."""
    text = "\n\n".join([*lines, *([code] if code else []), f"{button[0]}: {button[1]}", "--", foot])
    body = [f'<p style="margin:0 0 16px">{escape(line)}</p>' for line in lines]
    if code:
        body.append(f'<p style="margin:0 0 20px;font-size:34px;font-weight:800;letter-spacing:3px">{escape(code)}</p>')
    body.append(BUTTON.format(link=escape(button[1]), text=escape(button[0])))
    return text, PAGE.format(body="\n".join(body), foot=escape(foot))


class Letters:
    def __init__(self, url: str, people: Directory, store: Store, line: Line, passport: Passport, post: Post):
        self.url, self.people, self.store, self.line, self.passport, self.post = url, people, store, line, passport, post

    async def send(self, topic: str, body: dict):
        who = await self.people.account(UUID(body["person"]), fresh=True)
        if who is None or not self.post.on:
            return
        write = {"mail:confirm": self.confirm, "mail:reset": self.reset, "mail:match": self.match, "mail:approved": self.approved, "mail:declined": self.declined}[topic]
        # News goes to addresses that are confirmed. Otherwise a typing mistake would fill the mailbox of a stranger.
        if topic not in ("mail:confirm", "mail:reset") and not (who.confirmed and who.mails):
            return
        try:
            letter = await write(who, body)
        except NotFound:
            return  # it was removed in the meantime
        if letter:
            await self.post.send(who.email, *letter)
            log.info("sent %s", topic)

    async def confirm(self, who: Account, _):
        if who.confirmed:
            return None
        link = f"{self.url}/confirm?token={self.passport.note('confirm', 3 * DAY, sub=str(who.id), email=who.email)}"
        return "Confirm your e-mail address", *page(
            [f"Hello {who.name},", "Welcome to Sherlost. Press the button to confirm that this is your address.",
             "After that you can claim things, and you hear from us when we find yours."],
            ("Confirm my address", link), "Did you not make an account? Then you can ignore this mail. The link works for three days.")

    async def reset(self, who: Account, _):
        link = f"{self.url}/reset?token={self.passport.note('reset', 3600, sub=str(who.id), era=who.era)}"
        return "Choose a new password", *page(
            [f"Hello {who.name},", "Somebody asked for a new password for your account. If that was you, choose one here."], ("Choose a new password", link),
            "Was it not you? Then do nothing, and your password stays the same. The link works for one hour, and only once.")

    async def match(self, who: Account, body: dict):
        org: Org = await self.store.org(body["org"])
        report, item = await self.store.report(org, UUID(body["report"])), await self.store.item(org, UUID(body["item"]))
        m = await self.store.match(org, item.id, report.id)
        if not m or m["refused"] or item.status != "on_shelf" or report.status != "open" or not await self.line.allow(f"mail:{report.id}", 3, DAY):
            return None
        lost = f"“{report.describe}”" if report.describe else f"your {named(report)}"
        sure = "We are almost certain that we have it" if m["verdict"] == "tell" else "Something that looks like it came in"
        return f"{org.name}: is this yours?", *page(
            [f"Hello {who.name},", f"You are looking for {lost}. {sure}: a {named(item)} with number {tag(item.id)}.",
             "Have a look at the picture and answer one question to claim it."],
            ("Show me", f"{self.url}/at/{org.id}/lost/{report.id}"), "You get this mail because you reported something as lost. You can switch these mails off in your account.")

    async def approved(self, who: Account, body: dict):
        org: Org = await self.store.org(body["org"])
        claim = await self.store.get_claim(org, UUID(body["claim"]))
        if claim.status != ClaimStatus.APPROVED or not claim.code:
            return None
        item = await self.store.item(org, claim.item)
        where = " ".join(["Show this code at the lost property desk.", *([f"{org.desk}."] if org.desk else []), *([f"Open: {org.hours}."] if org.hours else [])])
        return f"Your {named(item)} is ready", *page(
            [f"Hello {who.name},", f"Your {named(item)} with number {tag(item.id)} is reserved for you at {org.name}.", where],
            ("Open my things", f"{self.url}/at/{org.id}/mine"), "Only you know this code. Whoever shows it gets the item.", f"{claim.code[:3]} {claim.code[3:]}")

    async def declined(self, who: Account, body: dict):
        org: Org = await self.store.org(body["org"])
        claim = await self.store.get_claim(org, UUID(body["claim"]))
        item = await self.store.item(org, claim.item)
        if claim.status != ClaimStatus.DECLINED:
            return None
        return f"About the {named(item)} you claimed", *page(
            [f"Hello {who.name},", f"The desk of {org.name} could not confirm that the {named(item)} with number {tag(item.id)} is yours.",
             "If you are sure that it is, go to the desk and tell them more about it.",
             "We keep comparing your report with everything that comes in."],
            ("Open my things", f"{self.url}/at/{org.id}/mine"), "You get this mail because you claimed something.")
