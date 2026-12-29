import { CheckIcon, DeviceMobileIcon, PrinterIcon, UsersThreeIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearch } from "wouter";
import { useData, useHere } from "./data";

type Steps = { found: boolean; lost: boolean; claimed: boolean; returned: boolean };

/** What the manager of a new place does, in this order. The page of each step shows no button, because they are already there. */
const STEPS: { done: keyof Steps; title: string; text: string; to: string; button: string; here: RegExp }[] = [
  { done: "found", title: "Somebody finds a backpack", text: "Play that person first. We give you a photo of it, so you only have to hand it in.", to: "/found?try", button: "Hand in a backpack", here: /^\/found/ },
  { done: "lost", title: "Its owner is looking for it", text: "Now that is you. You still have an older photo of your backpack.", to: "/lost?try", button: "Report it as lost", here: /^\/lost$/ },
  { done: "claimed", title: "Prove that it is yours", text: "Open the match. The answer to the question is JanSport, the name on the backpack.", to: "/mine", button: "Open my things", here: /^\/lost\// },
  { done: "returned", title: "The desk gives it back", text: "Remember the code you got, and type it at the desk.", to: "/desk", button: "Go to the desk", here: /^\/desk/ },
];

const off = {
  get: (id: string) => { try { return localStorage.getItem(`guide:${id}`) === "off"; } catch { return false; } },
  set: (id: string) => { try { localStorage.setItem(`guide:${id}`, "off"); } catch { /* private window */ } },
};

/** An empty place does not show what the app can do. So its manager plays the finder, the owner and the desk once. */
export function Guide() {
  const { org, role } = useHere();
  const [where] = useLocation();
  const [hidden, setHidden] = useState(() => off.get(org.id));
  const { data, reload } = useData<{ steps: Steps | null }>(role === "manager" && !hidden ? `/v1/${org.id}/first-steps` : null);
  const started = useRef(false); // the last words are only for somebody who was here for the first ones
  useEffect(() => { void reload(); }, [where, reload]);
  const steps = data?.steps;
  if (hidden || !steps) return null;
  if (!steps.returned) started.current = true;
  else if (!started.current) return null;
  const close = () => { off.set(org.id); setHidden(true); };

  const at = STEPS.findIndex((s) => !steps[s.done]);
  if (at < 0) return (
    <aside className="guide" aria-label="First steps">
      <div className="guide-text"><b>That is all there is to it</b><span>From lost to returned. Now get {org.name} ready for real people.</span></div>
      <p className="actions">
        <Link href="/poster" className="button button-plain" onClick={close}><PrinterIcon size={20} weight="fill" aria-hidden="true" /> Print the poster</Link>
        <Link href="/manage" className="button button-plain" onClick={close}><UsersThreeIcon size={20} weight="fill" aria-hidden="true" /> Invite colleagues</Link>
        <Link href="~/phone" className="button button-plain only-computer" onClick={close}><DeviceMobileIcon size={20} weight="fill" aria-hidden="true" /> Open it on your phone</Link>
        <button type="button" className="link" onClick={close}>Close</button>
      </p>
    </aside>
  );
  const step = STEPS[at];
  return (
    <aside className="guide" aria-label="First steps">
      <ol aria-label={`Step ${at + 1} of ${STEPS.length}`}>
        {STEPS.map((s, n) => <li key={s.done} className={steps[s.done] ? "done" : n === at ? "now" : ""}>{steps[s.done] ? <CheckIcon size={17} weight="bold" aria-label="Done" /> : n + 1}</li>)}
      </ol>
      <div className="guide-text"><b>{step.title}</b><span>{step.text}</span></div>
      <p className="actions">
        {!step.here.test(where) && <Link href={step.to} className="button button-call">{step.button}</Link>}
        <button type="button" className="link" onClick={close}>Skip</button>
      </p>
    </aside>
  );
}

/** Fills in one of our own photos, for whoever comes here from the guide. */
export function useSample(side: "found" | "lost", onFile: (f: File) => void): boolean {
  const trying = new URLSearchParams(useSearch()).has("try");
  const give = useRef(onFile);
  give.current = onFile;
  useEffect(() => {
    if (!trying) return;
    void fetch(`/try/${side}.jpg`).then((a) => a.blob()).then((b) => give.current(new File([b], `${side}.jpg`, { type: "image/jpeg" }))).catch(() => undefined);
  }, [trying, side]);
  return trying;
}
