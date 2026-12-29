import { useEffect, useState } from "react";
import { api, type Engine, type Numbers } from "./api";
import { useAction, useData, useHere, useOrg } from "./data";
import { Button, Trouble } from "./parts";

export function NumbersPage() {
  const org = useOrg();
  const { data: n, problem } = useData<Numbers>(`/v1/${org.id}/numbers?days=30`);
  return (
    <main className="numbers">
      <h1>The last 30 days</h1>
      <Trouble>{problem}</Trouble>
      {n && (
        <p className="story">
          <b>{n.found}</b> things came in and <b>{n.returned}</b> went back to their owner.{" "}
          {n.handed_over > 0 && <>In <b>{Math.round((100 * n.without_desk) / n.handed_over)}%</b> of the cases nobody at the desk had to decide anything. From claim to collection took <b>{duration(n.claim_seconds)}</b>, for half of them less.</>}
        </p>
      )}
      <EngineRoom />
    </main>
  );
}

function duration(s: number) {
  if (s < 90) return `${Math.max(1, Math.round(s))} seconds`;
  if (s < 5400) return `${Math.round(s / 60)} minutes`;
  return s < 172_800 ? `${Math.round(s / 3600)} hours` : `${Math.round(s / 86_400)} days`;
}

/** What is running right now. Start another worker and it appears here within seconds. */
function EngineRoom() {
  const org = useOrg();
  const [e, set] = useState<Engine>();
  const [problem, setProblem] = useState<string>();
  useEffect(() => {
    let live = true;
    const load = () => api<Engine>(`/v1/${org.id}/engine`).then((d) => { if (live) { set(d); setProblem(undefined); } }, (x) => live && setProblem(x.message));
    void load();
    const every = setInterval(load, 2000);
    return () => { live = false; clearInterval(every); };
  }, [org.id]);
  if (!e) return <Trouble>{problem}</Trouble>;
  const waiting = (e.line["line:look"] ?? 0) + (e.line["line:compare"] ?? 0);
  const workers = e.copies.filter((c) => c.role === "worker");
  const apps = e.copies.filter((c) => c.role === "api");
  const most = Math.max(4, ...e.looked.map((v, i) => v + e.compared[i]));
  return (
    <section>
      <h2>Engine room</h2>
      <p className="hint">Every machine here can be stopped or added while people keep working.</p>
      <div className="engine">
        <div className="lane">
          <h3>Web app <span>{apps.length} {apps.length === 1 ? "copy" : "copies"}</span></h3>
          <ul>{apps.map((c) => <li key={c.name} className={c.name === e.answered_by ? "you" : undefined}><b>{c.name}</b><span>{c.done.toLocaleString("en-GB")} answers{c.name === e.answered_by ? ", also this one" : ""}</span></li>)}</ul>
        </div>
        <div className="lane queue">
          <h3>Waiting line</h3>
          <p className="big">{waiting}</p>
          <p className="hint">{waiting === 1 ? "photo or comparison" : "photos and comparisons"}</p>
          {e.line["line:aside"] > 0 && <p className="bad">{e.line["line:aside"]} put aside after four failed tries</p>}
        </div>
        <div className="lane">
          <h3>Eyes <span>{workers.length} {workers.length === 1 ? "worker" : "workers"}</span></h3>
          <ul>{workers.map((c) => <li key={c.name} className={c.busy ? "busy" : undefined}><b>{c.name}</b><span>{c.busy ? (c.busy.startsWith("look") ? "looking at a photo" : "comparing") : "waiting"}, {c.done.toLocaleString("en-GB")} done</span></li>)}</ul>
        </div>
      </div>
      <figure className="bars">
        <figcaption>Work done per minute, last half hour. The vector index holds {e.vectors.toLocaleString("en-GB")} photos on {e.shards} database {e.shards === 1 ? "shard" : "shards"}.</figcaption>
        <div role="img" aria-label={`${e.looked.reduce((a, b) => a + b, 0)} photos looked at and ${e.compared.reduce((a, b) => a + b, 0)} compared in the last half hour`}>
          {e.looked.map((v, i) => <span key={i} title={`${v} looked at, ${e.compared[i]} compared`}><i style={{ height: `${(100 * e.compared[i]) / most}%` }} className="compared" /><i style={{ height: `${(100 * v) / most}%` }} className="looked" /></span>)}
        </div>
        <p className="key"><i className="looked" /> Photos looked at <i className="compared" /> Compared <span>Top of the chart: {most} per minute</span></p>
      </figure>
    </section>
  );
}

export function Rules() {
  const { org, reload } = useHere();
  const [rules, set] = useState({ tell_from: org.tell_from, show_from: org.show_from, self_service: org.self_service, keep_days: org.keep_days });
  const [saved, setSaved] = useState(false);
  const { busy, problem, run } = useAction();
  const change = (part: Partial<typeof rules>) => { set((old) => ({ ...old, ...part })); setSaved(false); };
  return (
    <section>
      <h2>House rules</h2>
      <form className="form rules" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api(`/v1/${org.id}/rules`, "PUT", rules); await reload(); setSaved(true); }); }}>
        <label><span>Tell the owner straight away from <b>{Math.round(rules.tell_from * 100)}%</b> sure</span>
          <input type="range" min={50} max={99} value={rules.tell_from * 100} onChange={(e) => change({ tell_from: +e.target.value / 100 })} /></label>
        <label><span>Show a match as a maybe from <b>{Math.round(rules.show_from * 100)}%</b> sure</span>
          <input type="range" min={5} max={60} value={rules.show_from * 100} onChange={(e) => change({ show_from: +e.target.value / 100 })} /></label>
        <label><span>Keep things for <b>{rules.keep_days} days</b></span>
          <input type="range" min={7} max={365} value={rules.keep_days} onChange={(e) => change({ keep_days: +e.target.value })} /></label>
        <label className="check"><input type="checkbox" checked={rules.self_service} onChange={(e) => change({ self_service: e.target.checked })} /> The desk does not have to decide when the match is clear and the answer is right and readable in the owner's photo</label>
        <Trouble>{problem}</Trouble>
        <p className="actions"><Button kind="main" type="submit" busy={busy}>Save the rules</Button>{saved && <span className="good" role="status">Saved. All copies use them from now on.</span>}</p>
      </form>
    </section>
  );
}
