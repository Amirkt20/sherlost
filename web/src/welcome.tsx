import type { ReactNode } from "react";
import { Link } from "wouter";
import { useSession } from "./data";
import { Page } from "./top";

const WALL: [string, string][] = [["hat", "sky"], ["speaker", "rose"], ["boot", "mint"], ["pencil-case", "peach"], ["backpack", "peach"], ["clock", "lilac"], ["mug", "rose"], ["lunch-box", "lilac"]];

/** The first thing anybody sees: a wall full of found things, and the shape of the one that is missing. */
export function WelcomePage() {
  return (
    <Page>
      <main className="welcome">
        <section className="hero">
          <div className="hero-text">
            <h1>Lost something? Show us a photo.</h1>
            <p className="lead">Sherlost compares it with everything on the lost property shelf, and writes to you when it turns up.</p>
            <p className="actions"><Link href="/signup" className="button button-call">Make an account</Link><Link href="/signin" className="button button-plain">Sign in</Link></p>
          </div>
          <div className="wall" aria-hidden="true">
            {WALL.map(([name, tint]) => (
              <span key={name} className={`niche t-${tint}${name === "backpack" ? " missing" : ""}`}>
                <img src={`/things/${name}.webp`} alt="" />
                {name === "backpack" && <i />}
              </span>
            ))}
          </div>
        </section>
        <section className="how">
          <h2>From lost to found</h2>
          <ol>
            <Step title="Somebody finds it" text="One photo is enough. Sherlost cuts the thing out, names it and hides what is printed on it."><span className="snap"><img src="/things/backpack.webp" alt="" /></span></Step>
            <Step title="We compare" text="Your old photo and the new one, detail by detail, also from another side."><Threads /></Step>
            <Step title="You collect it" text="Answer one question that only the owner can answer, and show your code at the desk."><span className="plate">482 913</span></Step>
          </ol>
        </section>
        <section className="offer">
          <div><h2>Do you run a station, a school or a gym?</h2><p>Open your own lost and found. Your desk only sees the doubtful cases; the clear ones arrange themselves.</p></div>
          <Link href="/places/new" className="button button-plain">Open a place</Link>
        </section>
      </main>
    </Page>
  );
}

function Step({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return <li><div className="scene" aria-hidden="true">{children}</div><h3>{title}</h3><p>{text}</p></li>;
}

function Threads() {
  const pairs = [[31, 26], [62, 40], [38, 58], [66, 74], [30, 84]];
  return (
    <svg className="threads" viewBox="0 0 260 110">
      <image href="/things/backpack.webp" x="4" y="5" width="80" height="100" /><image href="/things/backpack.webp" x="176" y="5" width="80" height="100" transform="translate(432 0) scale(-1 1)" />
      {pairs.map(([x, y]) => <g key={y}><path d={`M${x + 12} ${y}H${248 - x}`} /><circle cx={x + 12} cy={y} r="3.4" /><circle cx={248 - x} cy={y} r="3.4" /></g>)}
    </svg>
  );
}

export function PrivacyPage() {
  const { contact } = useSession();
  return (
    <Page>
      <main className="narrow prose">
        <h1>What we keep, and for how long</h1>
        <h2>Your photos</h2>
        <p>We only show the thing, never the room behind it. The position that a phone stores in a photo is removed. When you report a loss, nobody but you and the desk of that place can see your photos.</p>
        <h2>Things that say who you are</h2>
        <p>Pictures of keys, cards, passports and medicine are never shown to others. A clear photo of a key is enough to copy it. Printed words are blurred on every picture.</p>
        <h2>Your account</h2>
        <p>We keep your name, your e-mail address and a password that nobody can read, also not us. If you sign in with Google, we get your name and address from Google, and nothing else.</p>
        <h2>How long</h2>
        <p>Each place decides how long it keeps things, at most two years and usually three months. After that the photos and reports are deleted. The desk keeps a record of who collected what, because it has to answer for that.</p>
        <h2>Your rights</h2>
        <p>In your account you can download everything we know about you, switch off mails, and delete your account. Then your reports, photos and claims go for good.</p>
        <h2>Cookies</h2>
        <p>There is one, and it keeps you signed in. We do not follow you, and we do not show advertisements.</p>
        {contact && <><h2>Questions</h2><p>Write to <a href={`mailto:${contact}`}>{contact}</a>.</p></>}
      </main>
    </Page>
  );
}
