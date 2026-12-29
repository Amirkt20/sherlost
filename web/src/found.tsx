import { useState } from "react";
import { Link } from "wouter";
import { api, type Item, newId, shrink } from "./api";
import { localTime, nameOf, useAction, useData, useOrg, useSession } from "./data";
import { useSample } from "./guide";
import { DeskFacts } from "./panels";
import { Button, Field, Looking, Tag, Thing, tint, Trouble } from "./parts";
import { PhotoInput } from "./photo";
import { BackToShelf } from "./shelf";

export function FoundPage() {
  const org = useOrg();
  const [files, setFiles] = useState<File[]>([]);
  const trying = useSample("found", (f) => setFiles([f]));
  const [place, setPlace] = useState(trying || org.places.length === 1 ? org.places[0].id : ""); // no question when there is only one answer
  const [at, setAt] = useState(localTime());
  const [note, setNote] = useState("");
  const [id, setId] = useState(newId);
  const [sent, setSent] = useState(false);
  const { busy, problem, run } = useAction();

  const send = () => run(async () => {
    if (!files.length) throw new Error("Add a photo of what you found.");
    const form = new FormData();
    form.set("photo", await shrink(files[0]), "photo.jpg");
    form.set("place", place);
    form.set("found_at", new Date(at).toISOString());
    form.set("note", note);
    await api(`/v1/${org.id}/items/${id}`, "PUT", form);
    setSent(true);
  });
  const again = () => { setFiles([]); setNote(""); setAt(localTime()); setId(newId()); setSent(false); };

  if (sent) return <Received id={id} onAgain={again} />;
  return (
    <main className="narrow">
      <BackToShelf />
      <h1>What did you find?</h1>
      <form className="form" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <PhotoInput files={files} onChange={setFiles} most={1} label="Take a photo" hint="Put it on an empty spot, so the whole thing is visible." />
        <div className="pair">
          <Field label="Where was it?">
            {(id) => (
              <select id={id} value={place} onChange={(e) => setPlace(e.target.value)} required>
                <option value="" disabled>Choose a place</option>
                {org.places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            )}
          </Field>
          <Field label="When did you find it?">
            {(id) => <input id={id} type="datetime-local" value={at} max={localTime()} onChange={(e) => setAt(e.target.value)} required />}
          </Field>
        </div>
        <Field label="Anything the desk should know?" hint="Only the desk can read this.">
          {(id) => <input id={id} value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="It was under the last row of seats" />}
        </Field>
        <Trouble>{problem}</Trouble>
        <Button kind="main" type="submit" busy={busy}>Hand it in</Button>
      </form>
    </main>
  );
}

function Received({ id, onAgain }: { id: string; onAgain: () => void }) {
  const org = useOrg();
  const { data: item, problem } = useData<Item>(`/v1/${org.id}/items/${id}`, (n) => n.item === id);
  const looking = !item || item.status === "looking";
  return (
    <main className="narrow">
      <h1>{item?.status === "unreadable" ? "We cannot open this photo" : "Thank you for handing it in"}</h1>
      <Trouble>{problem}</Trouble>
      {looking && <Looking>We are looking at your photo.</Looking>}
      {item?.status === "unreadable" && <p>The file is damaged or not a photo. Please take a new one.</p>}
      {item && !looking && item.status !== "unreadable" && (
        <>
          <div className={`item-big ${tint(item)}`}><Thing item={item} eager /></div>
          <div>
            <p className="called">On the shelf it is called <strong>{nameOf(item)}</strong>.</p>
            <Correct item={item} />
          </div>
          {item.private && <p className="hint">Only you and the desk can see this picture. Others see a drawing, because a photo of a key or a card can be misused.</p>}
          <div className="handin">
            <p>Bring it to the lost property desk and write this number on it:</p>
            <Tag>{item.tag}</Tag>
          </div>
          <DeskFacts place={org} />
        </>
      )}
      <p className="actions">
        <Button onClick={onAgain}>{item?.status === "unreadable" ? "Take a new photo" : "Hand in another thing"}</Button>
        <Link href="/" className="button button-quiet">Go to the shelf</Link>
      </p>
    </main>
  );
}

/** The model is right most of the time. When it is not, a person fixes it in two taps. */
export function Correct({ item, onDone }: { item: Item; onDone?: () => void }) {
  const org = useOrg();
  const { kinds, colours } = useSession();
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState(item.kind ?? "");
  const [picked, setPicked] = useState(item.colours);
  const [hide, setHide] = useState(item.private);
  const { busy, problem, run } = useAction();
  if (!open)
    return <p className="hint">Is that not right? <button type="button" className="link" onClick={() => setOpen(true)}>Correct it</button></p>;
  const toggle = (c: string) => setPicked((old) => (old.includes(c) ? old.filter((x) => x !== c) : [...old, c].slice(-3)));
  return (
    <form className="form correct" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api(`/v1/${org.id}/items/${item.id}`, "PATCH", { kind, colours: picked, private: hide }); setOpen(false); onDone?.(); }); }}>
      <Field label="What is it?">
        {(id) => <select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>{kinds.map((k) => <option key={k}>{k}</option>)}</select>}
      </Field>
      <fieldset className="field">
        <legend>Which colours does it have?</legend>
        <div className="colours">
          {colours.map((c) => (
            <button key={c} type="button" aria-pressed={picked.includes(c)} onClick={() => toggle(c)}><i className={`dot dot-${c}`} />{c}</button>
          ))}
        </div>
      </fieldset>
      <label className="check"><input type="checkbox" checked={hide} onChange={(e) => setHide(e.target.checked)} /> Do not show the picture to others</label>
      <Trouble>{problem}</Trouble>
      <p className="actions"><Button kind="main" type="submit" busy={busy}>Save</Button><Button kind="quiet" onClick={() => setOpen(false)}>Cancel</Button></p>
    </form>
  );
}
