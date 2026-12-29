import { CheckCircleIcon, QuestionIcon, XCircleIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { api, type Claim, type Desk, type DeskClaim, type Item, type Shelf } from "./api";
import { ago, capital, day, nameOf, useAction, useData, useOrg } from "./data";
import { Evidence, Reasons } from "./evidence";
import { Correct } from "./found";
import { Button, Dialog, Tag, Thing, tint, Trouble } from "./parts";

export function DeskPage() {
  const org = useOrg();
  const { data, problem, reload } = useData<Desk>(`/v1/${org.id}/desk`);
  return (
    <main className="desk">
      <h1>Lost property desk</h1>
      <Trouble>{problem}</Trouble>
      <div className="desk-grid">
        <section>
          <h2>{data?.waiting.length ? `${data.waiting.length} ${data.waiting.length === 1 ? "claim needs" : "claims need"} your decision` : "No claims need a decision"}</h2>
          {data?.waiting.length === 0 && <p className="hint">Clear matches with the right answer are approved without you. Only the doubtful ones come here.</p>}
          {data?.waiting.map((c) => <Decision key={c.id} claim={c} taken={data.ready.some((r) => r.item === c.item)} onDone={reload} />)}
        </section>
        <HandOver ready={data?.ready ?? []} onDone={reload} />
      </div>
      <AllItems />
    </main>
  );
}

function Decision({ claim: c, taken, onDone }: { claim: DeskClaim; taken: boolean; onDone: () => Promise<void> }) {
  const org = useOrg();
  const { busy, problem, run } = useAction();
  const decide = (how: "approve" | "decline") => run(async () => { try { await api(`/v1/${org.id}/claims/${c.id}/${how}`, "POST"); } finally { await onDone(); } });
  const photo = c.lost?.photos[c.match?.photo ?? 0];
  const printed = c.thing.words ?? [];
  return (
    <article className="decision">
      <header><h3>{c.owner} says this is theirs: {nameOf(c.thing).toLowerCase()} <Tag>{c.thing.tag}</Tag></h3></header>
      {photo && !c.match?.reasons.text ? <Evidence mine={photo} theirs={c.thing} lines={c.match?.lines ?? []} whose={`Photo from ${c.owner}`} /> : <div className={`item-big ${tint(c.thing)}`}><Thing item={c.thing} eager /></div>}
      <div className="decision-text">
        <dl className="facts">
          <div><dt>Printed on it</dt><dd>{printed.length ? printed.join(", ") : "Nothing that we could read"}</dd></div>
          <div><dt>Their answer</dt><dd className="answer">{c.fits === true ? <CheckCircleIcon weight="fill" size={20} className="good" aria-label="Fits" /> : c.fits === false ? <XCircleIcon weight="fill" size={20} className="bad" aria-label="Does not fit" /> : <QuestionIcon weight="fill" size={20} aria-label="Check it yourself" />}{c.answer}</dd></div>
          {c.lost?.describe && <div><dt>They described it as</dt><dd>{capital(c.lost.describe)}</dd></div>}
          <div><dt>Found at</dt><dd>{c.thing.place}, {day(c.thing.found_at)}</dd></div>
          {c.lost && <div><dt>Lost at</dt><dd>{c.lost.place ? `${c.lost.place}, ` : ""}{day(c.lost.lost_at)}</dd></div>}
          {c.thing.note && <div><dt>Note from the finder</dt><dd>{c.thing.note}</dd></div>}
        </dl>
        <div>
          {c.match && <><p className="sure"><strong>{Math.round(c.match.sure * 100)}%</strong> sure it is the same thing</p><Reasons m={c.match} /></>}
          {c.match && !c.match.reasons.text && !c.match.reasons.words && printed.length > 0 && <p className="careful"><strong>Be careful:</strong> we could not read the printed words in their photo. It could be a copy of the picture on the shelf.</p>}
          {!c.match && <p>They picked it from the shelf, without a report.</p>}
        </div>
      </div>
      <Trouble>{problem ?? (taken ? "This item is already promised to someone else. Decline that claim first if it was a mistake." : undefined)}</Trouble>
      <p className="actions"><Button kind="main" busy={busy} disabled={taken} onClick={() => decide("approve")}>Approve</Button><Button kind="stop" busy={busy} onClick={() => decide("decline")}>Decline</Button></p>
    </article>
  );
}

function HandOver({ ready, onDone }: { ready: DeskClaim[]; onDone: () => Promise<void> }) {
  const org = useOrg();
  const [code, setCode] = useState("");
  const [done, setDone] = useState<Claim & { thing: Item }>();
  const { busy, problem, run } = useAction();
  const give = () => run(async () => { setDone(undefined); setDone(await api(`/v1/${org.id}/handovers`, "POST", { code })); setCode(""); await onDone(); });
  return (
    <section className="handover">
      <h2>Hand something over</h2>
      <form onSubmit={(e) => { e.preventDefault(); void give(); }}>
        <label htmlFor="code">Code from the owner</label>
        <div className="row">
          <input id="code" inputMode="numeric" autoComplete="off" placeholder="000 000" value={code.replace(/(\d{3})(?=\d)/, "$1 ")} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} />
          <Button kind="main" type="submit" busy={busy} disabled={code.length !== 6}>Hand over</Button>
        </div>
        <Trouble>{problem}</Trouble>
      </form>
      {done && <p className="state state-returned" role="status">{nameOf(done.thing)} {done.thing.tag} now belongs to {done.owner} again.</p>}
      <h3>{ready.length ? "Waiting to be collected" : "Nothing is waiting to be collected"}</h3>
      <ul className="list">
        {ready.map((c) => (
          <li key={c.id} className="flat"><span className={`small-thing ${tint(c.thing)}`}><Thing item={c.thing} /></span><span><strong>{nameOf(c.thing)}</strong> <Tag>{c.thing.tag}</Tag><br />for {c.owner}</span></li>
        ))}
      </ul>
    </section>
  );
}

const STATE: Record<Item["status"], string> = { looking: "New", on_shelf: "On the shelf", reserved: "Reserved", returned: "Returned", expired: "Removed", unreadable: "No usable photo" };

function AllItems() {
  const org = useOrg();
  const { data } = useData<Shelf>(`/v1/${org.id}/desk/items`);
  const [open, setOpen] = useState<string>();
  return (
    <section>
      <h2>Everything that came in</h2>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Number</th><th>Thing</th><th>Printed on it</th><th>Found at</th><th>When</th><th>Finder</th><th>State</th></tr></thead>
          <tbody>
            {data?.items.map((i) => (
              <tr key={i.id}>
                <td><button type="button" className="tag-button" onClick={() => setOpen(i.id)}><Tag>{i.tag}</Tag></button></td>
                <td>{nameOf(i)}</td><td>{i.words?.join(", ")}</td><td>{i.place}</td><td>{ago(i.found_at)}</td><td>{i.finder}</td><td>{STATE[i.status]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {open && <DeskItem id={open} onClose={() => setOpen(undefined)} />}
    </section>
  );
}

function DeskItem({ id, onClose }: { id: string; onClose: () => void }) {
  const org = useOrg();
  const { data: i, problem, reload } = useData<Item>(`/v1/${org.id}/items/${id}`, (n) => n.item === id);
  return (
    <Dialog title={i ? `${nameOf(i)}, ${i.tag}` : "Item"} onClose={onClose} wide>
      <Trouble>{problem}</Trouble>
      {i && (
        <div className="desk-item">
          {i.photo && <img src={i.photo} alt="The photo as it was taken" />}
          <div>
            <dl className="facts">
              <div><dt>Printed on it</dt><dd>{i.words?.length ? i.words.join(", ") : "Nothing that we could read"}</dd></div>
              {i.note && <div><dt>Note from the finder</dt><dd>{i.note}</dd></div>}
              <div><dt>Picture</dt><dd>{i.private ? "Hidden from others" : "Shown to others, with the words blurred"}</dd></div>
            </dl>
            <Correct item={i} onDone={reload} />
            <h3>What happened</h3>
            <ol className="history">{i.history?.map((h) => <li key={h.at + h.what}><strong>{h.who}</strong> {h.what}<br /><span className="hint">{day(h.at)}</span></li>)}</ol>
          </div>
        </div>
      )}
    </Dialog>
  );
}
