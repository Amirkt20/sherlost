import { MapPinIcon } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { Link, useLocation } from "wouter";
import { api, type Place } from "./api";
import { onlyHere, useAction, useSession } from "./data";
import { Name } from "./parts";

declare const __VERSION__: string; // from package.json, see vite.config.ts

/** The bar at the top. Inside a place it also shows the pages of that place. */
export function Top({ place, pages = [] }: { place?: Place; pages?: [to: string, text: string][] }) {
  const { person } = useSession();
  const [where] = useLocation();
  return (
    <>
      <header className="top">
        <Link href="~/" className="brand"><Name /></Link>
        {place && <Link href="~/places" className="here" title="Go to another place"><MapPinIcon size={19} weight="fill" aria-hidden="true" /><span>{place.name}</span></Link>}
        {pages.length > 0 && (
          <nav aria-label="Pages">
            {pages.map(([to, text]) => <Link key={to} href={to} aria-current={where === to ? "page" : undefined}>{text}</Link>)}
          </nav>
        )}
        {person
          ? <Link href="~/account" className="who" aria-label={`Your account, ${person.name}`}><i aria-hidden="true">{person.name.charAt(0).toUpperCase()}</i><span>{person.name}</span></Link>
          : where !== "/signin" && <Link href="~/signin" className="button button-plain small">Sign in</Link>}
      </header>
      <ConfirmBar />
    </>
  );
}

/** Shown until somebody has proven that the address is theirs. */
function ConfirmBar() {
  const { person, mail, mailbox } = useSession();
  const { busy, problem, run } = useAction();
  if (!person || person.confirmed || !mail) return null;
  return (
    <div className="bar" role="status">
      <p>{problem ?? <>Confirm your e-mail address to claim things. We sent a mail to <b>{person.email}</b>.</>}</p>
      <button type="button" className="link" disabled={busy} onClick={(e) => { const b = e.currentTarget; void run(async () => { await api("/v1/account/confirm/again", "POST"); b.textContent = "Sent again"; }); }}>Send it again</button>
      {mailbox && onlyHere(location.origin) && <a href={mailbox} target="_blank" rel="noreferrer">Open the test mailbox</a>}
    </div>
  );
}

/** A page outside a place. */
export function Page({ children }: { children: ReactNode }) {
  return <><Top />{children}<Foot /></>;
}

export function Foot() {
  return <footer className="foot"><Link href="~/privacy">Privacy</Link><Link href="~/places/new">Open a lost and found for your place</Link><span>Version {__VERSION__}</span></footer>;
}

export function Missing() {
  return <main className="narrow"><h1>This page got lost</h1><p>Even we cannot find it. <Link href="~/">Go to the start</Link></p></main>;
}
