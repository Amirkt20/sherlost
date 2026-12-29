"""Sending mail. Any mail server works; on a laptop it goes to a test mailbox that delivers nothing to the outside."""
from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from urllib.parse import unquote, urlsplit


class Post:
    def __init__(self, url: str, sender: str):
        self.to, self.sender = urlsplit(url) if url else None, sender

    @property
    def on(self) -> bool:
        return self.to is not None

    async def send(self, to: str, subject: str, text: str, html: str):
        if to.endswith(".example") and self.to.port != 1025:
            return  # the people of the demo have addresses that cannot exist, so only the test mailbox takes their mail
        letter = EmailMessage()
        letter["From"], letter["To"], letter["Subject"] = self.sender, to, subject
        letter["Date"], letter["Message-ID"] = formatdate(localtime=False), make_msgid(domain=parseaddr(self.sender)[1].rpartition("@")[2] or "sherlost")
        letter["Auto-Submitted"] = "auto-generated"
        letter.set_content(text)
        letter.add_alternative(html, subtype="html")
        await asyncio.to_thread(self._deliver, letter)

    def _deliver(self, letter: EmailMessage):
        where, safe = self.to, ssl.create_default_context()
        if where.scheme == "smtps":
            server = smtplib.SMTP_SSL(where.hostname, where.port or 465, timeout=15, context=safe)
        else:
            server = smtplib.SMTP(where.hostname, where.port or 587, timeout=15)
        with server:
            if where.scheme == "smtp" and (where.username or server.ehlo() and server.has_extn("starttls")):
                server.starttls(context=safe)  # a password is never sent without encryption
            if where.username:
                server.login(unquote(where.username), unquote(where.password or ""))
            server.send_message(letter)
