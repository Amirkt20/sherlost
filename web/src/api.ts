// Everything the screens know about the server.

export type Size = [number, number] | [];
export type Status = "looking" | "on_shelf" | "reserved" | "returned" | "expired" | "unreadable";

export type Item = {
  id: string; tag: string; status: Status; kind: string | null; colours: string[]; place: string; found_at: string; handed_in: string;
  size: Size; private: boolean; image: string | null; question: string;
  sure?: number; note?: string; photo?: string | null; words?: string[]; finder?: string; history?: { who: string; what: string; at: string }[];
};
export type Report = {
  id: string; status: "open" | "closed"; seen: boolean; kind: string | null; colours: string[]; describe: string; place: string | null;
  lost_at: string; made_at: string; owner: string; photos: { image: string; size: Size }[]; matches?: number; clear?: boolean;
};
export type Claim = {
  id: string; item: string; report: string | null; status: "waiting" | "approved" | "declined" | "returned"; answer: string; made_at: string;
  by_desk: boolean; owner: string; code?: string | null; fits?: boolean | null; sure?: number | null;
};
export type Match = {
  sure: number; clear: boolean; details: number | null; lines: [number, number, number, number][]; photo: number;
  reasons: { words: number; kind: boolean | null; colour: boolean | null; text: boolean; early?: boolean };
};
export type Role = "member" | "desk" | "manager";
export type Place = {
  id: string; name: string; places: { id: string; name: string }[]; desk: string; hours: string; domains: string[];
  keep_days: number; tell_from: number; show_from: number; self_service: boolean;
};
export type FrontDoor = Place & { waiting: number; role: Role | null };
export type Account = { id: string; name: string; email: string; confirmed: boolean; mails: boolean; has_password: boolean };
export type Me = {
  url: string; borrowed: boolean; person: Account | null; work: { id: string; name: string; role: Role }[]; providers: { id: string; name: string }[]; mail: boolean; mailbox: string | null; contact: string | null;
  demo: { password: string; people: { name: string; email: string; about: string }[] } | null; kinds: string[]; colours: string[];
};
export type Colleague = { id: string; name: string; email: string; role: Role; since: string };

export type Shelf = { items: Item[]; next: string | null; total: number; exact?: boolean; kinds: { kind: string; count: number }[] };
export type FullReport = Omit<Report, "matches"> & { matches: (Match & { item: Item; claim: Claim | null })[] };
export type Mine = { lost: Report[]; found: Item[]; claims: (Claim & { thing: Item })[] };
export type DeskClaim = Claim & { thing: Item; lost: Report | null; match: Match | null };
export type Desk = { waiting: DeskClaim[]; ready: DeskClaim[] };
export type Numbers = { found: number; returned: number; shelf: number; handed_over: number; without_desk: number; claim_seconds: number };
export type Engine = {
  copies: { role: "api" | "worker"; name: string; since: number; done: number; busy?: string }[]; line: Record<string, number>;
  looked: number[]; compared: number[]; vectors: number; answered_by: string; shards: number; now: number;
};

/** A problem with a message that can be shown as it is. */
export class Problem extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", body?: FormData | object): Promise<T> {
  const headers: Record<string, string> = { "x-sherlost": "1" };
  if (body && !(body instanceof FormData)) headers["content-type"] = "application/json";
  let answer: Response | undefined;
  // Reading, and sending something that has its own id, can be repeated without harm. So a tunnel or a restart is not the end of it.
  for (const pause of method === "GET" || method === "PUT" ? [800, 2500, 0] : [0]) {
    answer = await fetch(path, { method, headers, body: body instanceof FormData ? body : body && JSON.stringify(body) }).catch(() => undefined);
    if (!pause || (answer && ![502, 503, 504].includes(answer.status))) break;
    await new Promise((go) => setTimeout(go, pause));
  }
  if (!answer) throw new Problem("Sherlost cannot be reached. Check your connection and try again.", 0);
  const data = await answer.json().catch(() => null);
  if (answer.status === 401) dispatchEvent(new Event("signed-out"));
  if (!answer.ok) throw new Problem(data?.error ?? "Something went wrong. Please try again.", answer.status);
  return data as T;
}

/** UUID version 7, made on the phone. Sending the same form twice then still creates one thing. */
export function newId(): string {
  const b = crypto.getRandomValues(new Uint8Array(16));
  let t = Date.now();
  for (let i = 5; i >= 0; i--, t = Math.floor(t / 256)) b[i] = t % 256;
  b[6] = (b[6] & 0x0f) | 0x70;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return [h.slice(0, 8), h.slice(8, 12), h.slice(12, 16), h.slice(16, 20), h.slice(20)].join("-");
}

/** Shrinks a photo on the phone. It uploads faster, and the position where it was taken never leaves the phone. */
export async function shrink(file: File, longest = 1600): Promise<Blob> {
  try {
    const image = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, longest / Math.max(image.width, image.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.width * scale);
    canvas.height = Math.round(image.height * scale);
    canvas.getContext("2d")!.drawImage(image, 0, 0, canvas.width, canvas.height);
    image.close();
    return await new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error("empty"))), "image/jpeg", 0.88));
  } catch {
    return file; // the server opens more formats than the browser, so let it try
  }
}
