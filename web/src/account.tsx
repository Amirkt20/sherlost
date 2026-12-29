import { EyeIcon, EyeSlashIcon, GoogleLogoIcon, IdentificationBadgeIcon } from "@phosphor-icons/react";
import { type InputHTMLAttributes, type ReactNode, useEffect, useRef, useState } from "react";
import { Link, Redirect, useLocation, useSearch } from "wouter";
import { api } from "./api";
import { lastPlace, useAction, useSession } from "./data";
import { Button, Dialog, Field, Trouble } from "./parts";
import { Page } from "./top";

const ROLE = { desk: "work at the desk of", manager: "manage", member: "visit" };

/** Where to go after signing in. Only addresses inside the app count. */
function useThen() {
  const then = new URLSearchParams(useSearch()).get("then") ?? "/";
  return then.startsWith("/") && !then.startsWith("//") ? then : "/";
}

function Card({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <Page>
      <main className="entry">
        <section className="card"><h1>{title}</h1>{children}</section>
        {aside}
      </main>
    </Page>
  );
}

function Password({ label, hint, ...rest }: { label: string; hint?: string } & InputHTMLAttributes<HTMLInputElement>) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeSlashIcon : EyeIcon;
  return (
    <Field label={label} hint={hint}>
      {(id) => (
        <div className="password">
          <input {...rest} id={id} type={shown ? "text" : "password"} maxLength={200} required />
          <button type="button" onClick={() => setShown(!shown)} aria-label={shown ? "Hide the password" : "Show the password"}><Icon size={22} /></button>
        </div>
      )}
    </Field>
  );
}

/** Google, or the account of an organisation. In the demo, the Google button tells how to switch it on. */
function Providers({ then }: { then: string }) {
  const { providers, demo } = useSession();
  const [asking, setAsking] = useState(false);
  const google = providers.some((p) => p.id === "google");
  if (!providers.length && !demo) return null;
  return (
    <>
      {!google && demo && <Button className="wide-button" onClick={() => setAsking(true)}><GoogleLogoIcon size={21} weight="bold" aria-hidden="true" /> Continue with Google</Button>}
      {asking && <SwitchOnGoogle onClose={() => setAsking(false)} />}
      {providers.map((p) => (
        <a key={p.id} className="button button-plain wide-button" href={`/v1/signin/${p.id}?then=${encodeURIComponent(then)}`}>
          {p.id === "google" ? <GoogleLogoIcon size={21} weight="bold" aria-hidden="true" /> : <IdentificationBadgeIcon size={21} weight="fill" aria-hidden="true" />} Continue with {p.name}
        </a>
      ))}
      <p className="or"><span>or</span></p>
    </>
  );
}

/** Google wants to know every app that asks. So each Sherlost needs its own key, and only its owner can make that. */
function SwitchOnGoogle({ onClose }: { onClose: () => void }) {
  const address = `${location.origin}/v1/signin/google/back`;
  const [copied, setCopied] = useState(false);
  return (
    <Dialog title="Switch on Google" onClose={onClose}>
      <p>Google only lets people into apps that it knows. Your own key is free and takes about five minutes.</p>
      <ol className="steps">
        <li>Open the <a href="https://console.cloud.google.com/auth/overview" target="_blank" rel="noreferrer">Google Auth Platform</a>, choose <b>Get started</b>, and take <b>External</b> as audience.</li>
        <li>Under <b>Clients</b>, create a <b>Web application</b> with this redirect address:
          <span className="copy"><code>{address}</code><Button onClick={() => { void navigator.clipboard?.writeText(address).then(() => setCopied(true)); }}>{copied ? "Copied" : "Copy"}</Button></span>
        </li>
        <li>Put the two codes that you get in the file <code>.env</code>, after <code>GOOGLE_CLIENT_ID=</code> and <code>GOOGLE_CLIENT_SECRET=</code>.</li>
        <li>Run <code>sh start.sh</code> again. From then on this button signs you in.</li>
      </ol>
      <p className="hint">More about this is in docs/google.md.</p>
    </Dialog>
  );
}

export function SignInPage() {
  const { person, reload, demo, mail } = useSession();
  const then = useThen();
  const told = new URLSearchParams(useSearch()).get("problem") ?? undefined;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, problem, run } = useAction();
  const enter = (as: { email: string; password: string }) => run(async () => { await api("/v1/session", "POST", as); await reload(); });
  if (person) return <Redirect to={then} replace />;
  return (
    <Card title="Sign in" aside={demo && (
      <section className="visitors">
        <h2>Just looking around?</h2>
        <p>These people are part of the demo. Sign in as one of them to see Sherlost through their eyes.</p>
        <ul>{demo.people.map((p) => (
          <li key={p.email}><button type="button" disabled={busy} onClick={() => void enter({ email: p.email, password: demo.password })}><i aria-hidden="true">{p.name[0]}</i><span><b>{p.name}</b>{p.about}</span></button></li>
        ))}</ul>
      </section>
    )}>
      <Trouble>{problem ?? told}</Trouble>
      <Providers then={then} />
      <form className="form" onSubmit={(e) => { e.preventDefault(); void enter({ email, password }); }}>
        <Field label="E-mail address">{(id) => <input id={id} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />}</Field>
        <Password label="Password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        <Button kind="main" type="submit" busy={busy} className="wide-button">Sign in</Button>
      </form>
      <p className="spread">{mail && <Link href="/forgot">Forgot your password?</Link>}<Link href={`/signup?then=${encodeURIComponent(then)}`}>Make an account</Link></p>
    </Card>
  );
}

export function SignUpPage() {
  const { person, reload } = useSession();
  const then = useThen();
  const [form, set] = useState({ name: "", email: "", password: "" });
  const { busy, problem, run } = useAction();
  if (person) return <Redirect to={then} replace />;
  return (
    <Card title="Make an account">
      <Providers then={then} />
      <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api("/v1/accounts", "POST", form); await reload(); }); }}>
        <Field label="Your name" hint="The desk sees this name when you collect something.">{(id) => <input id={id} autoComplete="name" value={form.name} maxLength={60} onChange={(e) => set({ ...form, name: e.target.value })} required autoFocus />}</Field>
        <Field label="E-mail address" hint="We write to it when something looks like yours.">{(id) => <input id={id} type="email" autoComplete="username" value={form.email} onChange={(e) => set({ ...form, email: e.target.value })} required />}</Field>
        <Password label="Password" hint="At least 10 characters. A few words in a row work well." autoComplete="new-password" minLength={10} value={form.password} onChange={(e) => set({ ...form, password: e.target.value })} />
        <Trouble>{problem}</Trouble>
        <Button kind="main" type="submit" busy={busy} className="wide-button">Make my account</Button>
      </form>
      <p className="hint">Read <Link href="/privacy">what we keep and for how long</Link>. You can delete your account at any time.</p>
      <p>Do you have an account? <Link href={`/signin?then=${encodeURIComponent(then)}`}>Sign in</Link></p>
    </Card>
  );
}

export function ForgotPage() {
  const { mailbox } = useSession();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, problem, run } = useAction();
  return (
    <Card title="Choose a new password">
      {sent ? (
        <>
          <p role="status">If there is an account for {email}, a mail with a link is on its way. The link works for one hour.</p>
          {mailbox && <p><a href={mailbox} target="_blank" rel="noreferrer">Open the test mailbox</a></p>}
        </>
      ) : (
        <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api("/v1/account/forgot", "POST", { email }); setSent(true); }); }}>
          <Field label="E-mail address" hint="We send you a link.">{(id) => <input id={id} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />}</Field>
          <Trouble>{problem}</Trouble>
          <Button kind="main" type="submit" busy={busy} className="wide-button">Send me the link</Button>
        </form>
      )}
      <p><Link href="/signin">Back to signing in</Link></p>
    </Card>
  );
}

export function ResetPage() {
  const { reload } = useSession();
  const [, go] = useLocation();
  const token = new URLSearchParams(useSearch()).get("token") ?? "";
  const [password, setPassword] = useState("");
  const { busy, problem, run } = useAction();
  return (
    <Card title="Choose a new password">
      <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api("/v1/account/reset", "POST", { token, password }); await reload(); go("/", { replace: true }); }); }}>
        <Password label="New password" hint="At least 10 characters. Your other devices have to sign in again." autoComplete="new-password" minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />
        <Trouble>{problem}</Trouble>
        <Button kind="main" type="submit" busy={busy} className="wide-button">Save and sign in</Button>
      </form>
      {problem && <p><Link href="/forgot">Ask for a new link</Link></p>}
    </Card>
  );
}

export function ConfirmPage() {
  const { person, reload } = useSession();
  const token = new URLSearchParams(useSearch()).get("token") ?? "";
  const [state, setState] = useState<{ done?: boolean; problem?: string }>({});
  const asked = useRef(false);
  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    api("/v1/account/confirm", "POST", { token }).then(async () => { setState({ done: true }); await reload(); }, (e) => setState({ problem: e.message }));
  }, [token, reload]);
  return (
    <Card title={state.done ? "Your address is confirmed" : state.problem ? "That did not work" : "One moment"}>
      <Trouble>{state.problem}</Trouble>
      {state.done && <p>You can claim things now, and we write to you when something looks like yours.</p>}
      {(state.done || state.problem) && <Link href={person ? "/" : "/signin"} className="button button-main">{person ? "Continue" : "Sign in"}</Link>}
    </Card>
  );
}

export function JoinPage({ token }: { token: string }) {
  const { reload } = useSession();
  const [, go] = useLocation();
  const [who, setWho] = useState<{ place: { id: string; name: string }; role: "desk" | "manager"; from: string }>();
  const [gone, setGone] = useState<string>();
  const { busy, problem, run } = useAction();
  useEffect(() => { api<typeof who>(`/v1/invites/${token}`).then(setWho, (e) => setGone(e.message)); }, [token]);
  if (gone) return <Card title="This invitation does not work"><p>{gone}</p></Card>;
  if (!who) return <Card title="One moment">{null}</Card>;
  return (
    <Card title={`Join ${who.place.name}`}>
      <p>{who.from} invites you to {ROLE[who.role]} {who.place.name}.</p>
      <p className="hint">{who.role === "desk" ? "You decide about claims that are not clear, and hand things over." : "You set the rules, invite people for the desk and see the numbers."}</p>
      <Trouble>{problem}</Trouble>
      <Button kind="main" busy={busy} onClick={() => run(async () => { await api(`/v1/invites/${token}`, "POST"); await reload(); go(`/at/${who.place.id}/desk`, { replace: true }); })}>Join the team</Button>
    </Card>
  );
}

export function AccountPage() {
  const { person, work, reload } = useSession();
  const [, go] = useLocation();
  const [name, setName] = useState(person!.name);
  const [mails, setMails] = useState(person!.mails);
  const [saved, setSaved] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const { busy, problem, run } = useAction();
  const out = (path: string, method: string) => run(async () => { await api(path, method); lastPlace.set(null); await reload(); go("/", { replace: true }); });
  return (
    <Page>
      <main className="narrow">
        <h1>Your account</h1>
        <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api("/v1/account", "PATCH", { name, mails }); await reload(); setSaved(true); }); }}>
          <dl className="facts"><div><dt>E-mail address</dt><dd className="as-is">{person!.email}</dd></div></dl>
          <Field label="Your name">{(id) => <input id={id} autoComplete="name" value={name} maxLength={60} onChange={(e) => { setName(e.target.value); setSaved(false); }} required />}</Field>
          <label className="check"><input type="checkbox" checked={mails} onChange={(e) => { setMails(e.target.checked); setSaved(false); }} /> Send me a mail when something looks like mine, and when the desk decides</label>
          <Trouble>{problem}</Trouble>
          <p className="actions"><Button kind="main" type="submit" busy={busy}>Save</Button>{saved && <span className="good" role="status">Saved</span>}</p>
        </form>
        {work.length > 0 && (
          <section><h2>Where you work</h2><ul className="lines">{work.map((p) => <li key={p.id}><Link href={`/at/${p.id}/desk`}>{p.name}</Link><span>{p.role === "manager" ? "Manager" : "Desk"}</span></li>)}</ul></section>
        )}
        <NewPassword />
        <section>
          <h2>Signing out</h2>
          <p className="actions"><Button busy={busy} onClick={() => out("/v1/session", "DELETE")}>Sign out</Button><Button kind="quiet" busy={busy} onClick={() => out("/v1/account/sign-out-everywhere", "POST")}>Sign out on all devices</Button></p>
        </section>
        <section>
          <h2>Your data</h2>
          <p>Get a copy of everything we know about you, or delete your account with your reports and photos.</p>
          <p className="actions"><a className="button button-plain" href="/v1/account/copy" download>Download a copy</a><Button kind="stop" onClick={() => setLeaving(true)}>Delete my account</Button></p>
        </section>
        {leaving && <Leave onClose={() => setLeaving(false)} />}
      </main>
    </Page>
  );
}

function NewPassword() {
  const { person, reload } = useSession();
  const [old, setOld] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const { busy, problem, run } = useAction();
  return (
    <section>
      <h2>{person!.has_password ? "Change your password" : "Add a password"}</h2>
      {!person!.has_password && <p className="hint">You sign in with another service. With a password you can also sign in without it.</p>}
      <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api("/v1/account/password", "PUT", { old, password }); await reload(); setOld(""); setPassword(""); setDone(true); }); }}>
        {person!.has_password && <Password label="Old password" autoComplete="current-password" value={old} onChange={(e) => setOld(e.target.value)} />}
        <Password label="New password" hint="At least 10 characters. Your other devices have to sign in again." autoComplete="new-password" minLength={10} value={password} onChange={(e) => { setPassword(e.target.value); setDone(false); }} />
        <Trouble>{problem}</Trouble>
        <p className="actions"><Button type="submit" busy={busy}>Save the password</Button>{done && <span className="good" role="status">Saved</span>}</p>
      </form>
    </section>
  );
}

function Leave({ onClose }: { onClose: () => void }) {
  const { person, reload } = useSession();
  const [, go] = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, problem, run } = useAction();
  return (
    <Dialog title="Delete your account?" onClose={onClose}>
      <p>Your reports, photos and claims go for good. Things you handed in stay on the shelf, without your name.</p>
      <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api("/v1/account", "DELETE", { email, password }); lastPlace.set(null); await reload(); go("/", { replace: true }); }); }}>
        <Field label="Type your e-mail address">{(id) => <input id={id} type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} required />}</Field>
        {person!.has_password && <Password label="Password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />}
        <Trouble>{problem}</Trouble>
        <p className="actions"><Button kind="stop" type="submit" busy={busy}>Delete everything</Button><Button kind="quiet" onClick={onClose}>Keep my account</Button></p>
      </form>
    </Dialog>
  );
}
