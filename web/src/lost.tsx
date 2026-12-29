import { useState } from "react";
import { useLocation, useSearch } from "wouter";
import { api, type FullReport, newId, shrink } from "./api";
import { ago, capital, day, localTime, nameOf, useAction, useData, useOrg, useSession } from "./data";
import { Evidence, howSure, Reasons } from "./evidence";
import { useSample } from "./guide";
import { Button, Field, Looking, Tag, Thing, tint, Trouble } from "./parts";
import { PhotoInput } from "./photo";
import { BackToShelf, ClaimForm, ClaimState } from "./shelf";

export function LostPage() {
  const org = useOrg();
  const [, go] = useLocation();
  const search = new URLSearchParams(useSearch());
  const [files, setFiles] = useState<File[]>([]);
  useSample("lost", (f) => setFiles([f]));
  const [describe, setDescribe] = useState(search.get("describe") ?? "");
  const [place, setPlace] = useState("");
  const [at, setAt] = useState(localTime(new Date(Date.now() - 24 * 3_600_000)));
  const [id] = useState(newId);
  const { busy, problem, run } = useAction();

  const send = () => run(async () => {
    if (!files.length && describe.trim().length < 3) throw new Error("Add a photo or describe what you lost.");
    const form = new FormData();
    for (const f of await Promise.all(files.map((f) => shrink(f)))) form.append("photos", f, "photo.jpg");
    form.set("describe", describe);
    form.set("place", place);
    form.set("lost_at", new Date(at).toISOString());
    await api(`/v1/${org.id}/reports/${id}`, "PUT", form);
    go(`/lost/${id}`);
  });

  return (
    <main className="narrow">
      <BackToShelf />
      <h1>What did you lose?</h1>
      <form className="form" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <PhotoInput files={files} onChange={setFiles} most={3} label="Add a photo of it" hint="An old picture is fine, also when other things are on it." />
        <Field label="Describe it" hint="With a photo this is optional. Without one, name the colour, the kind and the brand.">
          {(id) => <input id={id} value={describe} onChange={(e) => setDescribe(e.target.value)} maxLength={300} placeholder="Black backpack with a red zip" />}
        </Field>
        <div className="pair">
          <Field label="Where did you last have it?">
            {(id) => (
              <select id={id} value={place} onChange={(e) => setPlace(e.target.value)}>
                <option value="">I do not know</option>
                {org.places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            )}
          </Field>
          <Field label="When did you last have it?">
            {(id) => <input id={id} type="datetime-local" value={at} max={localTime()} onChange={(e) => setAt(e.target.value)} required />}
          </Field>
        </div>
        <Trouble>{problem}</Trouble>
        <Button kind="main" type="submit" busy={busy}>Look for it</Button>
      </form>
    </main>
  );
}

export function ReportPage({ id }: { id: string }) {
  const org = useOrg();
  const { mail } = useSession();
  const [, go] = useLocation();
  const { data: r, problem, reload } = useData<FullReport>(`/v1/${org.id}/reports/${id}`, (n) => n.report === id || n.claim !== undefined);
  const { busy, problem: failed, run } = useAction();
  if (!r) return <main className="narrow"><BackToShelf /><Trouble>{problem}</Trouble></main>;
  const [best, ...others] = r.matches;
  const refuse = (item: string) => run(async () => { await api(`/v1/${org.id}/reports/${id}/refuse/${item}`, "POST"); await reload(); });
  const close = () => run(async () => { await api(`/v1/${org.id}/reports/${id}`, "DELETE"); go("/mine"); });
  const claim = r.matches.map((m) => m.claim).find((c) => c && c.status !== "declined");
  const title = !r.seen ? "Looking for it" : claim ? { waiting: "The desk is checking your claim", approved: "It is ready for you", returned: "You have it back", declined: "" }[claim.status]
    : best ? howSure(best) : r.status === "closed" ? "This report is closed" : "It is not on the shelf yet";

  return (
    <main className="report">
      <BackToShelf />
      <h1>{title}</h1>
      <Trouble>{problem ?? failed}</Trouble>
      {!r.seen && <Looking>We are comparing it with everything on the shelf.</Looking>}
      {r.seen && best && (
        <section className="best">
          {r.photos[best.photo] && !best.reasons.text && best.item.image
            ? <Evidence mine={r.photos[best.photo]} theirs={best.item} lines={best.lines} />
            : <div className={`item-big ${tint(best.item)}`}><Thing item={best.item} eager /></div>}
          <div className="best-text">
            <div>
              <h2>{nameOf(best.item)} <Tag>{best.item.tag}</Tag></h2>
              <p>Found at {best.item.place}, {day(best.item.found_at)}.</p>
              <Reasons m={best} />
            </div>
            <div>
              {best.claim ? <ClaimState claim={best.claim} /> : best.item.status === "on_shelf" ? (
                <>
                  <ClaimForm item={best.item} report={id} onDone={reload} />
                  <Button kind="quiet" busy={busy} onClick={() => refuse(best.item.id)}>This is not mine</Button>
                </>
              ) : <p>Somebody else is about to collect this.</p>}
            </div>
          </div>
        </section>
      )}
      {r.seen && others.length > 0 && (
        <section>
          <h2>Other things that look like it</h2>
          <ul className="others">
            {others.map((m) => (
              <li key={m.item.id}>
                <div className={`small-thing ${tint(m.item)}`}><Thing item={m.item} /></div>
                <div>
                  <strong>{nameOf(m.item)}</strong> <Tag>{m.item.tag}</Tag>
                  <p>{m.item.place}, {ago(m.item.found_at)}</p>
                  {m.claim ? <ClaimState claim={m.claim} /> : (
                    <details><summary>This one is mine</summary><ClaimForm item={m.item} report={id} onDone={reload} /></details>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {r.seen && r.status === "open" && (
        <section className="waiting">
          {!best && <p>Everything that comes in is compared with your report. We tell you here{mail && " and by mail"} when something looks like yours.</p>}
          <div className="mine-summary">
            {r.photos.map((p) => <img key={p.image} src={p.image} alt="Your photo" />)}
            <p>{r.describe ? capital(r.describe) : nameOf(r)}<br /><span className="hint">Lost {r.place ? `at ${r.place}, ` : ""}{day(r.lost_at)}</span></p>
          </div>
          {!claim && <Button kind="quiet" busy={busy} onClick={close}>I found it myself</Button>}
        </section>
      )}
    </main>
  );
}
