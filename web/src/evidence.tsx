import { useEffect, useMemo, useState } from "react";
import type { Match, Size } from "./api";

type Side = { image: string | null; size: Size };
const MOST = 26;

/** The two photos side by side, with lines between the details that are the same on both. */
export function Evidence({ mine, theirs, lines, whose = "Your photo" }: { mine?: Side; theirs: Side; lines: Match["lines"]; whose?: string }) {
  const narrow = useNarrow();
  const [W, H] = narrow ? [600, 1040] : [1000, 520];
  const paneW = narrow ? 600 : 500;
  const paneH = narrow ? 520 : 520;
  const place = (side: Side, n: number) => {
    const [w, h] = side.size.length ? side.size : [1, 1];
    const scale = Math.min((paneW - 90) / w, (paneH - 120) / h);
    const [x0, y0] = narrow ? [0, n * paneH] : [n * paneW, 0];
    return { x: x0 + (paneW - w * scale) / 2, y: y0 + 72 + (paneH - 100 - h * scale) / 2, w: w * scale, h: h * scale };
  };
  const shown = useMemo(() => {
    const step = Math.max(1, lines.length / MOST);
    return Array.from({ length: Math.min(MOST, lines.length) }, (_, i) => lines[Math.floor(i * step)]);
  }, [lines]);
  if (!mine?.image || !theirs.image) return null;
  const [a, b] = [place(mine, 0), place(theirs, 1)];
  return (
    <svg className="evidence" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${whose} and the photo from the shelf${lines.length ? `, with ${lines.length} details that are the same` : ""}`}>
      <rect width={paneW} height={paneH} className="pane-mine" />
      <rect x={narrow ? 0 : paneW} y={narrow ? paneH : 0} width={paneW} height={paneH} className="pane-theirs" />
      <text x="24" y="44">{whose}</text>
      <text x={narrow ? 24 : paneW + 24} y={narrow ? paneH + 44 : 44}>On the shelf</text>
      <image href={mine.image} x={a.x} y={a.y} width={a.w} height={a.h} />
      <image href={theirs.image} x={b.x} y={b.y} width={b.w} height={b.h} />
      {shown.map(([x1, y1, x2, y2], i) => {
        const p = { x1: a.x + x1 * a.w, y1: a.y + y1 * a.h, x2: b.x + x2 * b.w, y2: b.y + y2 * b.h };
        return (
          <g key={i} className="thread" style={{ animationDelay: `${i * 28}ms` }}>
            <line {...p} className="thread-edge" pathLength={1} />
            <line {...p} pathLength={1} />
            <circle cx={p.x1} cy={p.y1} r="5" />
            <circle cx={p.x2} cy={p.y2} r="5" />
          </g>
        );
      })}
    </svg>
  );
}

function useNarrow() {
  const query = "(max-width: 640px)";
  const [narrow, set] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const media = matchMedia(query);
    const change = () => set(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  return narrow;
}

export function howSure(m: Pick<Match, "sure" | "clear">): string {
  if (m.clear) return "This is almost certainly yours";
  return m.sure >= 0.4 ? "This looks like yours" : "This could be yours";
}

export function Reasons({ m }: { m: Match }) {
  const reasons = [
    m.lines.length > 0 && m.details ? `${m.details} small details are the same` : null,
    m.reasons.words > 0 ? (m.reasons.words === 1 ? "The same word is printed on it" : `${m.reasons.words} printed words are the same`) : null,
    m.reasons.kind && !m.reasons.text ? "It is the same kind of thing" : null,
    m.reasons.colour ? "It has the same colour" : null,
    m.reasons.text ? "It fits your description" : null,
  ].filter(Boolean);
  return (
    <>
      {reasons.length > 0 && <ul className="reasons">{reasons.map((r) => <li key={r as string}>{r}</li>)}</ul>}
      {m.reasons.early && <p className="early">But it was found before the time of the loss in the report. That time may be wrong.</p>}
    </>
  );
}
