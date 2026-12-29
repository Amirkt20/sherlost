"""Turns an address and a password into the mail setting, but only after a real mail has gone out with it. Used by setup.sh"""
from __future__ import annotations

import asyncio
import smtplib
import sys
from urllib.parse import quote

from .infra.post import Post


def setting(server: str, address: str, password: str) -> str:
    host, _, port = server.strip().partition(":")
    port = port or "465"
    password = "".join(password.split())  # Google shows its app passwords with spaces, and they are not part of it
    login = f"{quote(address, safe='')}:{quote(password, safe='')}@" if password else ""
    return f"{'smtps' if port == '465' else 'smtp'}://{login}{host}:{port}"


async def main() -> int:
    server, address, password = [*(line.strip() for line in sys.stdin.read().split("\n")), "", "", ""][:3]
    url = setting(server, address, password)
    try:
        await Post(url, f"Sherlost <{address}>").send(address, "Sherlost can send mail now", "This mail proves it. You do not have to do anything.",
                                                     "<p>This mail proves it. You do not have to do anything.</p>")
    except smtplib.SMTPAuthenticationError:
        print("   The mail server refused this address or password. With Gmail, use an app password and not your own.", file=sys.stderr)
        return 1
    except (OSError, ValueError, smtplib.SMTPException) as error:
        print(f"   The mail server {server} did not answer as it should: {error}", file=sys.stderr)
        return 1
    print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
