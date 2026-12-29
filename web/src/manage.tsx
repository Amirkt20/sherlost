import { CopyIcon, DeviceMobileIcon, PrinterIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { Link, useLocation } from "wouter";
import { api, type Colleague, type Role } from "./api";
import { capital, lastPlace, onlyHere, useAction, useData, useHere, useSession } from "./data";
import { Rules } from "./numbers";
import { Button, Dialog, Field, Name, Trouble } from "./parts";
import { Code } from "./phone";
import { lines, PlaceFields } from "./places";

export function ManagePage() {
  const { org, reload } = useHere();
  const [form, set] = useState({ name: org.name, desk: org.desk, hours: org.hours, spots: org.places.map((p) => p.name).join("\n") });
  const [domains, setDomains] = useState(org.domains.join("\n"));
  const [saved, setSaved] = useState(false);
  const { busy, problem, run } = useAction();
  return (
    <main className="narrow">
      <h1>{org.name}</h1>
      <section className="card own">
        <h2>Hang up the poster</h2>
        <p>It has a code to scan. People come straight to this place, whether they lost or found something.</p>
        <p className="actions">
          <Link href="/poster" className="button button-plain"><PrinterIcon size={20} weight="fill" aria-hidden="true" /> See the poster</Link>
          <Link href="~/phone" className="button button-plain only-computer"><DeviceMobileIcon size={20} weight="fill" aria-hidden="true" /> Open it on your phone</Link>
        </p>
      </section>
      <Team />
      <section>
        <h2>About this place</h2>
        <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api(`/v1/${org.id}/place`, "PATCH", { ...form, spots: lines(form.spots), domains: lines(domains) }); await reload(); setSaved(true); }); }}>
          <PlaceFields form={form} onChange={(f) => { set(f); setSaved(false); }} />
          <Field label="Only for people with these e-mail addresses" hint="One domain on each line, such as university.edu. Leave it empty to help everybody. Anyone can always hand something in.">
            {(id) => <textarea id={id} rows={2} value={domains} onChange={(e) => { setDomains(e.target.value); setSaved(false); }} />}
          </Field>
          <Trouble>{problem}</Trouble>
          <p className="actions"><Button kind="main" type="submit" busy={busy}>Save</Button>{saved && <span className="good" role="status">Saved</span>}</p>
        </form>
      </section>
      <Rules />
      <Closing />
    </main>
  );
}

function Closing() {
  const { org } = useHere();
  const { reload } = useSession();
  const [, go] = useLocation();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const { busy, problem, run } = useAction();
  return (
    <section>
      <h2>Stop using Sherlost here</h2>
      <p>Closing removes this place with everything that was found and lost here.</p>
      <Button kind="stop" onClick={() => setOpen(true)}>Close this place</Button>
      {open && (
        <Dialog title={`Close ${org.name}?`} onClose={() => setOpen(false)}>
          <p>All things, photos, reports and claims of this place go for good.</p>
          <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api(`/v1/${org.id}/place`, "DELETE", { name }); lastPlace.set(null); await reload(); go("~/places", { replace: true }); }); }}>
            <Field label="Type the name of the place">{(id) => <input id={id} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} required />}</Field>
            <Trouble>{problem}</Trouble>
            <p className="actions"><Button kind="stop" type="submit" busy={busy}>Close it for good</Button><Button kind="quiet" onClick={() => setOpen(false)}>Keep it</Button></p>
          </form>
        </Dialog>
      )}
    </section>
  );
}

function Team() {
  const { org } = useHere();
  const { person } = useSession();
  const { data, reload } = useData<{ staff: Colleague[] }>(`/v1/${org.id}/staff`);
  const [link, setLink] = useState<{ text: string; role: Role }>();
  const [copied, setCopied] = useState(false);
  const { busy, problem, run } = useAction();
  const invite = (role: Role) => run(async () => { setLink({ text: (await api<{ link: string }>(`/v1/${org.id}/invites`, "POST", { role })).link, role }); setCopied(false); });
  const appoint = (id: string, role: Role) => run(async () => { await api(`/v1/${org.id}/staff/${id}`, "PUT", { role }); await reload(); });
  return (
    <section>
      <h2>The team</h2>
      <ul className="lines">
        {data?.staff.map((p) => (
          <li key={p.id}>
            <span><b>{p.name}</b>{p.id === person?.id ? " (you)" : ""}<br /><small>{p.email}</small></span>
            <select aria-label={`Role of ${p.name}`} value={p.role} disabled={busy} onChange={(e) => void appoint(p.id, e.target.value as Role)}>
              <option value="desk">Desk</option><option value="manager">Manager</option><option value="member">Remove from the team</option>
            </select>
          </li>
        ))}
      </ul>
      <Trouble>{problem}</Trouble>
      <p className="actions"><Button busy={busy} onClick={() => invite("desk")}>Invite somebody for the desk</Button><Button kind="quiet" busy={busy} onClick={() => invite("manager")}>Invite a manager</Button></p>
      {link && (
        <div className="invite" role="status">
          <p>Send this link to one person. It makes them {link.role === "desk" ? "part of the desk" : "a manager"}, works once, and only for a week.</p>
          <div className="row">
            <input readOnly value={link.text} aria-label="Invitation link" onFocus={(e) => e.target.select()} />
            <Button onClick={() => { void navigator.clipboard?.writeText(link.text).then(() => setCopied(true)); }}><CopyIcon size={19} weight="bold" aria-hidden="true" /> {copied ? "Copied" : "Copy"}</Button>
          </div>
        </div>
      )}
    </section>
  );
}

/** A4, ready to print. The code leads straight to this place. */
export function PosterPage() {
  const { org } = useHere();
  const { url, borrowed } = useSession();
  const address = `${url}/at/${org.id}`;
  return (
    <main className="poster-page">
      <p className="actions no-print"><Button kind="main" onClick={() => print()}><PrinterIcon size={20} weight="fill" aria-hidden="true" /> Print it</Button><Link href="/manage" className="button button-quiet">Back</Link></p>
      {onlyHere(url) && <p className="card own no-print">This code only works on this computer. <Link href="~/phone">Give Sherlost an address for phones</Link> before you print it.</p>}
      {borrowed && <p className="card own no-print">You can try this code now, but the address changes the next time you share. For a poster that stays, Sherlost needs its own address: see docs/going-live.md.</p>}
      <article className="poster">
        <Name />
        <h1>Lost something?<br />Found something?</h1>
        <Code text={address} />
        <p className="poster-how">Scan this code and take one photo.</p>
        <footer><b>{org.name}</b>{org.desk && <span>{capital(org.desk)}</span>}{org.hours && <span>{org.hours}</span>}<span className="poster-address">{address.replace(/^https?:\/\//, "")}</span></footer>
      </article>
    </main>
  );
}
