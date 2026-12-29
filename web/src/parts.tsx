import {
  FirstAidKitIcon, HandHeartIcon, IdentificationCardIcon, KeyIcon, PackageIcon, UmbrellaIcon, WarningIcon, XIcon,
} from "@phosphor-icons/react";
import { type ButtonHTMLAttributes, type ReactNode, useEffect, useId, useRef } from "react";
import type { Item, Size } from "./api";

/** The eye behind the magnifying glass. */
export function Mark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeLinecap="round">
        <circle cx="26" cy="26" r="18" strokeWidth="8.5" />
        <path d="M41 41 55 55" strokeWidth="11" />
      </g>
      <circle cx="26" cy="26" r="5.6" fill="currentColor" />
    </svg>
  );
}

/** The name on an enamel plate, like the number next to a front door. A magnifying glass is its o. */
export function Name() {
  return (
    <span className="name" role="img" aria-label="Sherlost">
      <span aria-hidden="true">Sherl</span>
      <svg viewBox="0 0 30 34" aria-hidden="true">
        <g fill="none" stroke="currentColor" strokeLinecap="round">
          <circle cx="12.5" cy="12.5" r="9.6" strokeWidth="5.2" />
          <path d="m20.4 20.4 6 7.4" strokeWidth="5.8" />
        </g>
      </svg>
      <span aria-hidden="true">st</span>
    </span>
  );
}

export const LostIcon = UmbrellaIcon;
export const FoundIcon = HandHeartIcon;

const HIDDEN = { Keys: KeyIcon, Card: IdentificationCardIcon, Passport: IdentificationCardIcon, Medicine: FirstAidKitIcon };

/** The thing itself, without the room it was photographed in. Keys, cards and medicine are only drawn. */
export function Thing({ item, eager = false }: { item: Pick<Item, "image" | "kind" | "size" | "private" | "status">; eager?: boolean }) {
  if (item.image) {
    const [w, h] = item.size as [number, number];
    return <img src={item.image} width={w} height={h} alt="" loading={eager ? "eager" : "lazy"} decoding="async" draggable={false} />;
  }
  const Icon = HIDDEN[item.kind as keyof typeof HIDDEN] ?? PackageIcon;
  return (
    <span className="drawn">
      <Icon weight="fill" aria-hidden="true" />
    </span>
  );
}

/** The number plate of an item. */
export function Tag({ children }: { children: ReactNode }) {
  return <span className="tag">{children}</span>;
}

/** The colour behind a thing is chosen so that the thing stands out: something blue stands in front of peach. */
const BEHIND: Record<string, string> = {
  blue: "peach", navy: "peach", teal: "rose", green: "rose", purple: "mint", red: "sky", orange: "sky", pink: "mint", yellow: "lilac", brown: "sky", beige: "sky", black: "lilac", white: "peach", grey: "mint",
};
export const tint = (thing: { colours: string[] }) => `t-${BEHIND[thing.colours[0]] ?? "sky"}`;

export function Button({ kind = "plain", busy, children, ...rest }: { kind?: "main" | "plain" | "quiet" | "stop" | "call"; busy?: boolean } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" {...rest} className={`button button-${kind} ${rest.className ?? ""}`} disabled={busy || rest.disabled} aria-busy={busy || undefined}>
      {children}
    </button>
  );
}

export function Trouble({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return (
    <p className="trouble" role="alert">
      <WarningIcon weight="fill" size={20} aria-hidden="true" />
      <span>{children}</span>
    </p>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && <p className="hint">{hint}</p>}
      {children(id)}
    </div>
  );
}

export function Dialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} className={wide ? "wide" : undefined} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }} onClick={(e) => e.target === ref.current && onClose()}>
      <div className="dialog-body">
        <header>
          <h2 id={id}>{title}</h2>
          <button type="button" className="close" onClick={onClose} aria-label="Close"><XIcon size={22} weight="bold" /></button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

/** Shown while a worker looks at the photo. */
export function Looking({ children }: { children: ReactNode }) {
  return (
    <div className="looking" role="status">
      <Mark size={34} />
      <p>{children}</p>
    </div>
  );
}

export const shape = (size: Size) => (size.length ? size[0] / size[1] : 1);
