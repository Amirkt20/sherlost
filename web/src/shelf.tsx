import { MagnifyingGlassIcon, XIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "wouter";
import { api, type Claim, type Item, type Shelf } from "./api";
import { ago, day, nameOf, useAction, useData, useOrg } from "./data";
import { DeskFacts, StartPanels } from "./panels";
import { Button, Dialog, Tag, Thing, tint, Trouble } from "./parts";

/** How tall things stand next to each other, so a pencil case does not look as big as a suitcase. */
const TALL: Record<string, number> = {
  Backpack: 1, Suitcase: 1, Jacket: 1, Hoodie: 1, Trousers: 1, "Heater or fan": 1, Decoration: 1, Umbrella: 0.95, "Sports bag": 0.8, "Tote bag": 0.95, "Paper bag": 0.95,
  Skateboard: 0.9, Racket: 1, Instrument: 1, Handbag: 0.82, Helmet: 0.7, Shoes: 0.6, Boots: 0.86, Shirt: 0.9, Laptop: 0.74, Bottle: 0.9, Speaker: 0.66, Cup: 0.56, Headphones: 0.72,
  Keyboard: 0.42, Tablet: 0.7, Book: 0.74, Notebook: 0.7, "Lunch box": 0.76, "Pencil case": 0.46, Drink: 0.58, Snack: 0.6, "Chewing gum": 0.46, Medicine: 0.46, Phone: 0.6, Hat: 0.56, Scarf: 0.62, Gloves: 0.62,
  "Computer mouse": 0.32, Earbuds: 0.34, Keys: 0.42, Card: 0.38, Passport: 0.5, Wallet: 0.42, Glasses: 0.34, Sunglasses: 0.42, Watch: 0.46, Clock: 0.86, Ring: 0.24, "USB stick": 0.24, Toy: 0.86, "Game console": 0.62,
};
export const tall = (kind: string | null) => TALL[kind ?? ""] ?? 0.55;

export function ShelfPage() {
  const org = useOrg();
  const [, go] = useLocation();
  const [say, setSay] = useState("");
  const [asked, setAsked] = useState("");
  const [kind, setKind] = useState<string>();
  const [open, setOpen] = useState<Item>();
  useEffect(() => {
    const wait = setTimeout(() => setAsked(say.trim().length >= 2 ? say.trim() : ""), 350);
    return () => clearTimeout(wait);
  }, [say]);

  const query = asked ? `?say=${encodeURIComponent(asked)}` : kind ? `?kind=${encodeURIComponent(kind)}` : "";
  const { data, problem } = useData<Shelf>(`/v1/${org.id}/shelf${query}`, (n) => !!n.item);
  const last = useRef<Shelf>(undefined);
  if (data) last.current = data;
  const shelf = data ?? last.current; // keep the old shelf in place while a new search runs
  const more = useMore(`/v1/${org.id}/shelf`, asked ? null : data?.next ?? null, kind);
  const items = [...(shelf?.items ?? []), ...(data ? more.items : [])];

  return (
    <>
      <main className="shelf-page">
        <StartPanels lost="/lost" found="/found" />
        <div className="shelf-top">
          <h1>{shelf ? count(shelf.total) : "The shelf"} at {org.name}</h1>
          <form className="search" role="search" onSubmit={(e) => { e.preventDefault(); setAsked(say.trim()); }}>
            <MagnifyingGlassIcon size={22} weight="bold" aria-hidden="true" />
            <input value={say} onChange={(e) => setSay(e.target.value)} placeholder="Describe it, like: black earbuds" aria-label="Search the shelf in your own words" maxLength={200} />
            {say && <button type="button" onClick={() => setSay("")} aria-label="Clear the search"><XIcon size={18} weight="bold" /></button>}
          </form>
          {!asked && shelf && shelf.kinds.length > 1 && (
            <div className="kinds" role="group" aria-label="Show one kind">
              {shelf.kinds.slice(0, 8).map((k) => (
                <button type="button" key={k.kind} aria-pressed={kind === k.kind} onClick={() => setKind(kind === k.kind ? undefined : k.kind)}>
                  {k.kind} <span>{k.count}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <Trouble>{problem}</Trouble>
        {asked && data?.exact === false && items.length > 0 && <p className="closest">Nothing fits exactly. These come closest.</p>}
        {items.length > 0 && (
          <ul className={`boards${data ? "" : " old"}`}>
            {items.map((i, n) => (
              <li key={i.id}>
                <button type="button" className="spot" onClick={() => setOpen(i)} aria-label={`${nameOf(i)}, found at ${i.place} ${ago(i.found_at)}`}>
                  <span className={`niche ${tint(i)}`} style={{ "--tall": tall(i.kind) } as React.CSSProperties}><Thing item={i} eager={n < 12} /></span>
                  <Tag>{i.tag}</Tag>
                  <b>{nameOf(i)}</b>
                  <span className="where">{i.place}, {ago(i.found_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {data && items.length === 0 && (
          <div className="empty">
            <p>{asked ? "Nothing on the shelf fits that description." : "Nobody handed anything in yet."}</p>
            <Button kind="main" onClick={() => go(asked ? `/lost?describe=${encodeURIComponent(asked)}` : "/lost")}>Report it as lost</Button>
            <p className="hint">Then we compare it with everything that comes in, and tell you.</p>
          </div>
        )}
        {more.next && <p className="more"><Button busy={more.busy} onClick={more.load}>Show more</Button></p>}
      </main>
      {open && <ItemDialog item={open} onClose={() => setOpen(undefined)} />}
    </>
  );
}

export const count = (n: number) => (n === 0 ? "Nothing is waiting" : n === 1 ? "One thing is waiting" : `${n} things are waiting`);

function useMore(path: string, next: string | null, kind?: string) {
  const [items, setItems] = useState<Item[]>([]);
  const [after, setAfter] = useState<string | null>(null);
  const { busy, run } = useAction();
  useEffect(() => { setItems([]); setAfter(next); }, [next, kind]);
  const load = () => run(async () => {
    const page = await api<Shelf>(`${path}?before=${after}${kind ? `&kind=${encodeURIComponent(kind)}` : ""}`);
    setItems((old) => [...old, ...page.items]);
    setAfter(page.next);
  });
  return { items, next: after, busy, load };
}

function ItemDialog({ item, onClose }: { item: Item; onClose: () => void }) {
  const [claiming, setClaiming] = useState(false);
  return (
    <Dialog title={nameOf(item)} onClose={onClose}>
      <div className={`item-big ${tint(item)}`}><Thing item={item} eager /></div>
      <dl className="facts">
        <div><dt>Number</dt><dd><Tag>{item.tag}</Tag></dd></div>
        <div><dt>Found at</dt><dd>{item.place}</dd></div>
        <div><dt>Found on</dt><dd>{day(item.found_at)}</dd></div>
        {item.colours.length > 0 && <div><dt>Colour</dt><dd>{item.colours.join(" and ")}</dd></div>}
      </dl>
      {item.private && !item.image && <p className="hint">We do not show pictures of keys, cards and medicine. The desk can see it.</p>}
      {item.status !== "on_shelf" ? <p>Somebody is about to collect this.</p> : claiming ? <ClaimForm item={item} /> : (
        <Button kind="main" onClick={() => setClaiming(true)}>This is mine</Button>
      )}
    </Dialog>
  );
}

/** Ask for something the picture does not show, then either give the code or pass it to the desk. */
export function ClaimForm({ item, report, onDone }: { item: Item; report?: string; onDone?: () => void }) {
  const org = useOrg();
  const [answer, setAnswer] = useState("");
  const [claim, setClaim] = useState<Claim>();
  const { busy, problem, run } = useAction();
  if (claim) return <ClaimState claim={claim} />;
  return (
    <form className="claim" onSubmit={(e) => { e.preventDefault(); void run(async () => { setClaim(await api<Claim>(`/v1/${org.id}/claims`, "POST", { item: item.id, report, answer })); onDone?.(); }); }}>
      <label htmlFor="answer">{item.question}</label>
      <div className="row">
        <input id="answer" value={answer} onChange={(e) => setAnswer(e.target.value)} required maxLength={300} autoFocus autoComplete="off" />
        <Button kind="main" type="submit" busy={busy}>Claim it</Button>
      </div>
      <Trouble>{problem}</Trouble>
    </form>
  );
}

export function ClaimState({ claim }: { claim: Claim }) {
  const org = useOrg();
  if (claim.status === "approved" && claim.code)
    return (
      <div className="ticket" role="status">
        <p>It is reserved for you. Show this code at the desk:</p>
        <strong className="code plate">{claim.code.slice(0, 3)} {claim.code.slice(3)}</strong>
        <DeskFacts place={org} />
      </div>
    );
  const text = {
    waiting: "The desk is checking your answer. You will see it here as soon as they decide.",
    approved: "It is reserved. The owner has the code.",
    declined: "The desk could not confirm that this is yours. You can always go there and ask.",
    returned: "You have it back.",
  }[claim.status];
  return <p className={`state state-${claim.status}`} role="status">{text}</p>;
}

export function BackToShelf() {
  return <p className="back"><Link href="/">Back to the shelf</Link></p>;
}
