import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, type Me, type Place, Problem, type Role } from "./api";

export type Session = Me & { reload: () => Promise<void> };
export const SessionContext = createContext<Session>(null!);
export const useSession = () => useContext(SessionContext);

/** The place that is open now, and what this person may do there. */
export type Here = { org: Place; role: Role; reload: () => Promise<void> };
export const PlaceContext = createContext<Here>(null!);
export const useHere = () => useContext(PlaceContext);
export const useOrg = () => useHere().org;
export const isStaff = (role: Role) => role !== "member";

/** Where this browser was last. Only a convenience: without it, people choose their place again. */
export const lastPlace = {
  get: () => { try { return localStorage.getItem("place"); } catch { return null; } },
  set: (id: string | null) => { try { if (id) localStorage.setItem("place", id); else localStorage.removeItem("place"); } catch { /* private window */ } },
};

export type News = { item?: string; report?: string; claim?: string; news?: string };
const listeners = new Set<(n: News) => void>();

/** Some tunnels hold live messages back. Then nothing is heard, and the screens look for themselves more often. */
const line = { deaf: false };

/** One open line to the server for the whole app. It only says that something changed. */
export function useLive(path: string | null, onNews: (n: News) => void) {
  const latest = useRef(onNews);
  latest.current = onNews;
  useEffect(() => {
    if (!path) return;
    const source = new EventSource(path);
    let patience = setTimeout(() => { line.deaf = true; }, 3000);
    const hear = () => { clearTimeout(patience); line.deaf = false; };
    source.addEventListener("hello", hear);
    source.onerror = () => { clearTimeout(patience); patience = setTimeout(() => { line.deaf = true; }, 3000); };
    source.onmessage = (e) => {
      const news = JSON.parse(e.data) as News;
      latest.current(news);
      listeners.forEach((tell) => tell(news));
    };
    return () => { source.close(); hear(); };
  }, [path]);
}

/** Loads something, and loads it again when the server says it changed. Now and then as well, to be safe. */
export function useData<T>(path: string | null, about?: (n: News) => boolean) {
  const [state, set] = useState<{ path: string | null; data?: T; problem?: string }>({ path });
  const wanted = useRef(path);
  wanted.current = path;

  const looked = useRef(0);

  const load = useCallback(async () => {
    if (!path) return;
    looked.current = Date.now();
    try {
      const data = await api<T>(path);
      if (wanted.current === path) set({ path, data });
    } catch (e) {
      if (wanted.current === path) set((old) => ({ path, data: old.path === path ? old.data : undefined, problem: (e as Problem).message }));
    }
  }, [path]);

  const filter = useRef(about);
  filter.current = about;
  useEffect(() => {
    void load();
    let soon: ReturnType<typeof setTimeout> | undefined;
    const heard = (n: News) => {
      if (filter.current && !filter.current(n)) return;
      clearTimeout(soon);
      soon = setTimeout(load, 120);
    };
    listeners.add(heard);
    const slow = setInterval(() => { if (!document.hidden && Date.now() - looked.current > (line.deaf ? 4_000 : 30_000)) void load(); }, 1000);
    return () => {
      listeners.delete(heard);
      clearInterval(slow);
      clearTimeout(soon);
    };
  }, [load]);

  const fresh = state.path === path;
  return { data: fresh ? state.data : undefined, problem: fresh ? state.problem : undefined, reload: load };
}

/** Runs one action at a time and keeps the message when it fails. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  const run = useCallback(async (work: () => Promise<unknown>) => {
    setBusy(true);
    setProblem(undefined);
    try {
      await work();
      listeners.forEach((tell) => tell({})); // what this person just did may change something else on the screen
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, problem, run };
}

export function ago(iso: string): string {
  const minutes = Math.max(0, (Date.now() - Date.parse(iso)) / 60_000);
  if (minutes < 2) return "just now";
  if (minutes < 60) return `${Math.round(minutes)} minutes ago`;
  if (minutes < 60 * 36) return minutes < 90 ? "an hour ago" : `${Math.round(minutes / 60)} hours ago`;
  return `${Math.round(minutes / 1440)} days ago`;
}

export function day(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** "Black earbuds", or something sensible while the photo is still being looked at. */
export function nameOf(thing: { kind: string | null; colours: string[] }): string {
  if (!thing.kind) return "Something";
  const colour = thing.colours[0];
  return colour ? `${capital(colour)} ${thing.kind.toLowerCase()}` : thing.kind;
}

/** The value for a date and time field, in the time zone of the person. */
export function localTime(at = new Date()): string {
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

/** Whether an address only works on the computer where Sherlost runs. */
export const onlyHere = (url: string) => /^https?:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(url);
