"""The rules for accounts and places. Plain functions, like the rest of the core."""
from __future__ import annotations

import re
import unicodedata

from .things import NotAllowed, Org

# The first guesses of every attacker that are long enough to pass the length check.
COMMON = frozenset("""
1234567890 12345678910 0123456789 0987654321 1111111111 0000000000 1q2w3e4r5t 1qaz2wsx3edc qwertyuiop qwerty12345 qwerty123456 q1w2e3r4t5
password12 password123 password1234 password1! passw0rd123 iloveyou123 iloveyou12 welcome123 welcome1234 letmein123 administrator changeme123
abcdefghij abcd123456 abc123456789 football123 basketball1 superman123 sunshine123 princess123 lostandfound sherlost123
""".split())
TAKEN = frozenset("account accounts place places session sessions invite invites signin me sso new api www admin".split())  # words in our own addresses


def clean_email(text: str) -> str:
    text = text.strip().lower()
    if len(text) > 254 or not re.fullmatch(r"[^@\s,;<>\"]{1,64}@[a-z0-9.\-\u0080-\uffff]+\.[a-z0-9\-\u0080-\uffff]{2,}", text):
        raise NotAllowed("This does not look like an e-mail address.")
    return text


def clean_name(text: str) -> str:
    text = " ".join("".join(c for c in text if unicodedata.category(c)[0] != "C").split())
    if not 1 <= len(text) <= 60:
        raise NotAllowed("Please give a name of at most 60 letters.")
    return text


def check_password(password: str, email: str):
    """Length beats strange rules about symbols. Only what everybody tries first is refused."""
    plain, own = password.lower(), email.split("@")[0]
    if len(password) < 10:
        raise NotAllowed("Use at least 10 characters. A few words in a row work well.")
    if plain in COMMON or len(set(plain)) < 4:
        raise NotAllowed("Many people use this password, so it is easy to guess. Please choose another one.")
    if len(own) >= 4 and own in plain:
        raise NotAllowed("Please do not use your e-mail address in the password.")


def address(name: str) -> str:
    """Riverside Station becomes riverside-station: the last part of its web address."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    word = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:32].strip("-")
    return word if len(word) >= 2 and word not in TAKEN else f"place-{word}".strip("-")


def clean_domain(text: str) -> str:
    text = text.strip().lower().lstrip("@")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]*\.[a-z]{2,}", text):
        raise NotAllowed(f"“{text}” is not an e-mail domain. It should look like university.edu.")
    return text


def belongs(org: Org, email: str, confirmed: bool) -> bool:
    """A place can trust the accounts of its own organisation only. An address counts once it is confirmed."""
    if not org.domains:
        return True
    domain = email.rpartition("@")[2]
    return confirmed and any(domain == d or domain.endswith("." + d) for d in org.domains)
