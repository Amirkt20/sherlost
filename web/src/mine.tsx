import { Link } from "wouter";
import type { Item, Mine } from "./api";
import { ago, capital, nameOf, useData, useOrg } from "./data";
import { Tag, Thing, tint, Trouble } from "./parts";
import { ClaimState } from "./shelf";

const ITEM_STATE: Record<Item["status"], string> = {
  looking: "We are looking at the photo", on_shelf: "On the shelf", reserved: "The owner is about to collect it", returned: "Back with its owner",
  expired: "Nobody collected it in time", unreadable: "The photo could not be opened",
};

export function MinePage() {
  const org = useOrg();
  const { data, problem } = useData<Mine>(`/v1/${org.id}/mine`);
  return (
    <main className="narrow">
      <h1>My things</h1>
      <Trouble>{problem}</Trouble>
      {data && (
        <>
          <section>
            <h2>Lost</h2>
            {data.lost.length === 0 && <p className="hint">You have not reported anything. <Link href="/lost">Report something you lost</Link></p>}
            <ul className="list">
              {data.lost.map((r) => {
                const claim = data.claims.find((c) => c.report === r.id);
                return (
                  <li key={r.id}>
                    <Link href={`/lost/${r.id}`}>
                      <span className={`small-thing ${tint(r)}`}>{r.photos[0] ? <img src={r.photos[0].image} alt="" /> : <Thing item={{ image: null, kind: r.kind, size: [], private: false, status: "on_shelf" }} />}</span>
                      <span><strong>{r.describe ? capital(r.describe) : nameOf(r)}</strong><br />Reported {ago(r.made_at)}</span>
                      <span className={r.clear && r.status === "open" ? "good" : undefined}>
                        {r.status === "closed" ? "Closed" : claim ? { waiting: "The desk is checking", approved: "Ready to collect", declined: "Not confirmed", returned: "You have it back" }[claim.status]
                          : !r.seen ? "Looking for it" : r.clear ? "We think we have it" : r.matches ? `${r.matches} possible` : "Not found yet"}
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
          {data.claims.some((c) => !c.report) && (
            <section>
              <h2>Claimed</h2>
              <ul className="list">
                {data.claims.filter((c) => !c.report).map((c) => (
                  <li key={c.id} className="flat"><span className={`small-thing ${tint(c.thing)}`}><Thing item={c.thing} /></span><div><strong>{nameOf(c.thing)}</strong> <Tag>{c.thing.tag}</Tag><ClaimState claim={c} /></div></li>
                ))}
              </ul>
            </section>
          )}
          <section>
            <h2>Found</h2>
            {data.found.length === 0 && <p className="hint">Nothing yet. <Link href="/found">Hand in something you found</Link></p>}
            <ul className="list">
              {data.found.map((i) => (
                <li key={i.id} className="flat">
                  <span className={`small-thing ${tint(i)}`}><Thing item={i} /></span>
                  <span><strong>{nameOf(i)}</strong> <Tag>{i.tag}</Tag><br />{i.place}, {ago(i.found_at)}</span>
                  <span className={i.status === "returned" ? "good" : undefined}>{ITEM_STATE[i.status]}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </main>
  );
}
