"""Plays the whole story through the screens, in a real browser: signing up, opening a place, losing, finding, claiming, collecting, leaving.

    pip install playwright && playwright install chromium
    python tools/story.py --app http://localhost:8080 --mailbox http://localhost:8025

It needs a fresh demo, because Mila can collect her backpack only once. Use --pictures to keep a picture of each step.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import Page, expect, sync_playwright

DEMO = Path(__file__).parents[1] / "demo"
LENA, FIRST, SECOND = f"lena{int(time.time())}@example.org", "three blue bicycles", "four green ladders"


class Story:
    def __init__(self, browser, app: str, mailbox: str, pictures: Path | None):
        self.browser, self.app, self.mailbox, self.pictures = browser, app, mailbox, pictures
        self.pages: list[Page] = []
        self.complaints: list[str] = []
        self.start = time.time()

    def person(self) -> Page:
        """A new person with a browser of their own."""
        page = self.browser.new_context(viewport={"width": 1240, "height": 900}).new_page()
        page.set_default_timeout(20_000)
        page.on("pageerror", lambda e: self.complaints.append(str(e)))
        # A refused request also shows up here. Those belong to the story, everything else does not.
        page.on("console", lambda m: m.type in ("error", "warning") and "status of 4" not in m.text and self.complaints.append(m.text))
        self.pages.append(page)
        return page

    def visitor(self, name: str) -> Page:
        page = self.person()
        page.goto(self.app + "/signin")
        page.get_by_role("button", name=name).click()
        page.wait_for_url("**/places")
        return page

    def mail(self, to: str, subject: str) -> str:
        for _ in range(80):
            for m in httpx.get(self.mailbox + "/api/v1/messages?limit=50").json()["messages"]:
                if m["To"][0]["Address"] == to and subject in m["Subject"]:
                    return httpx.get(f"{self.mailbox}/api/v1/message/{m['ID']}").json()["Text"]
            time.sleep(0.5)
        raise AssertionError(f"no mail “{subject}” for {to}")

    def done(self, what: str, page: Page):
        print(f"{time.time() - self.start:6.1f} s  {what}", flush=True)
        if self.pictures:
            page.screenshot(path=self.pictures / f"{what.lower().replace(' ', '-')}.png", full_page=True)


def link(mail: str) -> str:
    return re.findall(r"https?://\S+", mail)[0]


def play(s: Story):
    lena = s.person()
    lena.goto(s.app)
    lena.get_by_role("link", name="Make an account").click()
    lena.get_by_label("Your name").fill("Lena")
    lena.get_by_label("E-mail address").fill(LENA)
    lena.get_by_label("Password", exact=True).fill(FIRST)
    lena.get_by_role("button", name="Make my account").click()
    lena.wait_for_url("**/places")
    lena.goto(link(s.mail(LENA, "Confirm")))
    expect(lena.get_by_role("heading", name="Your address is confirmed")).to_be_visible()
    s.done("Lena has an account", lena)

    lena.goto(s.app + "/places/new")
    lena.get_by_label("Name of the place").fill("Harbour Gym")
    lena.get_by_label("Where is the lost property desk?").fill("At the bar")
    lena.get_by_label("When is it open?").fill("Every day, 9:00 to 21:00")
    lena.get_by_label("Where do people lose and find things?").fill("Changing room\nSauna\nEntrance")
    lena.get_by_role("button", name="Open it").click()
    lena.wait_for_url("**/manage")
    gym = lena.url.rsplit("/", 1)[0]
    s.done("Lena opened a place", lena)

    guide = lena.locator(".guide")
    guide.get_by_role("link", name="Hand in a backpack").click()
    lena.locator(".preview img").wait_for()
    lena.get_by_role("button", name="Hand it in").click()
    guide.get_by_role("link", name="Report it as lost").click()
    lena.locator(".preview img").wait_for()
    lena.get_by_role("button", name="Look for it").click()
    question = lena.get_by_label("What is printed on it?")
    question.wait_for(timeout=180_000)  # the photos of the demo may still be in the line
    question.fill("JanSport")
    lena.get_by_role("button", name="Claim it").click()
    code = lena.locator(".code").inner_text()
    guide.get_by_role("link", name="Go to the desk").click()
    lena.get_by_label("Code from the owner").fill(code)
    lena.get_by_role("button", name="Hand over").click()
    expect(guide).to_contain_text("That is all there is to it")
    s.done("Lena followed the guide", lena)
    guide.get_by_role("link", name="Invite colleagues").click()
    lena.wait_for_url("**/manage")
    lena.get_by_role("button", name="Invite somebody for the desk").click()
    invitation = lena.get_by_label("Invitation link").input_value()

    sam = s.person()
    sam.goto(invitation)
    sam.get_by_role("button", name="Sam").click()  # signs in, and comes back to the invitation
    sam.get_by_role("button", name="Join the team").click()
    sam.wait_for_url("**/desk")
    s.done("Sam works at the desk", sam)

    lena.goto(gym + "/lost")
    lena.locator("input[type=file]").set_input_files(DEMO / "lost" / "teddy-bear.jpg")
    lena.get_by_role("button", name="Look for it").click()
    lena.wait_for_url("**/lost/*")
    s.done("Lena lost her bear", lena)
    sam.goto(gym + "/found")
    sam.locator("input[type=file]").set_input_files(DEMO / "found" / "teddy-bear.jpg")
    sam.get_by_label("Where was it?").select_option(label="Sauna")
    sam.get_by_role("button", name="Hand it in").click()
    handed_in = time.time()
    lena.locator(".best").wait_for(timeout=60_000)  # nobody touches her screen, it changes by itself
    s.done("Lena sees the bear", lena)
    print(f"          {time.time() - handed_in:.1f} seconds after Sam handed it in")
    s.mail(LENA, "is this yours")

    mila = s.visitor("Mila")
    mila.goto(s.app + "/at/riverside-station/mine")
    mila.get_by_role("link", name="My blue school backpack").click()
    mila.locator("svg.evidence line").first.wait_for(state="attached", timeout=120_000)
    mila.get_by_label("What is printed on it?").fill("JanSport")
    s.done("Mila sees why it is hers", mila)
    mila.get_by_role("button", name="Claim it").click()
    code = mila.locator(".code").inner_text()
    assert code in s.mail("mila@demo.example", "is ready"), "the code in the mail is another one"
    joris = s.visitor("Joris")
    joris.goto(s.app + "/at/riverside-station/desk")
    joris.get_by_label("Code from the owner").fill(code)
    joris.get_by_role("button", name="Hand over").click()
    joris.locator(".state-returned").wait_for()
    s.done("Joris gave it back", joris)

    lena.goto(s.app + "/account")
    lena.get_by_role("button", name="Sign out", exact=True).click()
    lena.wait_for_url(s.app + "/")
    lena.goto(s.app + "/forgot")
    lena.get_by_label("E-mail address").fill(LENA)
    lena.get_by_role("button", name="Send me the link").click()
    lena.goto(link(s.mail(LENA, "Choose a new password")))
    lena.get_by_label("New password").fill(SECOND)
    lena.get_by_role("button", name="Save and sign in").click()
    lena.wait_for_url(lambda url: "/reset" not in url)
    s.done("Lena has a new password", lena)

    lena.goto(gym + "/manage")
    lena.get_by_role("button", name="Close this place").click()
    lena.get_by_label("Type the name of the place").fill("Harbour Gym")
    lena.get_by_role("button", name="Close it for good").click()
    lena.wait_for_url("**/places")
    lena.goto(s.app + "/account")
    lena.get_by_role("button", name="Delete my account").click()
    lena.get_by_label("Type your e-mail address").fill(LENA)
    lena.locator("dialog").get_by_label("Password", exact=True).fill(SECOND)
    lena.get_by_role("button", name="Delete everything").click()
    lena.wait_for_url(s.app + "/")
    s.done("Lena left and took her data", lena)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--app", default="http://localhost:8080")
    p.add_argument("--mailbox", default="http://localhost:8025")
    p.add_argument("--pictures", type=Path)
    p.add_argument("--chrome", help="the browser to use, when it is not the one of Playwright")
    a = p.parse_args()
    if a.pictures:
        a.pictures.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as play_with:
        browser = play_with.chromium.launch(executable_path=a.chrome, args=["--no-sandbox"] if a.chrome else [])
        s = Story(browser, a.app.rstrip("/"), a.mailbox.rstrip("/"), a.pictures)
        try:
            play(s)
        except Exception:
            for n, page in enumerate(s.pages):
                print(f"screen {n} was at {page.url}: {page.locator('body').inner_text()[:400]!r}", file=sys.stderr)
                if a.pictures:
                    page.screenshot(path=a.pictures / f"stopped-{n}.png", full_page=True)
            raise
        browser.close()
    assert not s.complaints, f"the browser complained: {s.complaints}"
    print("The whole story works.")


if __name__ == "__main__":
    main()
