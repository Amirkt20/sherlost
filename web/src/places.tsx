import { CaretRightIcon, MagnifyingGlassIcon, StorefrontIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { Link, useLocation } from "wouter";
import { api, type Place } from "./api";
import { useAction, useData, useSession } from "./data";
import { Button, Field, Trouble } from "./parts";
import { Page } from "./top";

export function ChoosePage() {
  const { person, work } = useSession();
  const [say, setSay] = useState("");
  const { data, problem } = useData<{ places: { id: string; name: string; desk: string }[] }>(`/v1/places?say=${encodeURIComponent(say.trim())}`);
  return (
    <Page>
      <main className="narrow">
        <h1>Where did it happen, {person!.name.split(" ")[0]}?</h1>
        <form className="search" role="search" onSubmit={(e) => e.preventDefault()}>
          <MagnifyingGlassIcon size={22} weight="bold" aria-hidden="true" />
          <input value={say} onChange={(e) => setSay(e.target.value)} placeholder="Name of the station, school or gym" aria-label="Find a place" maxLength={80} />
        </form>
        <Trouble>{problem}</Trouble>
        <ul className="choices">
          {data?.places.map((p) => (
            <li key={p.id}>
              <Link href={`/at/${p.id}`}>
                <StorefrontIcon size={28} weight="fill" aria-hidden="true" />
                <span><b>{p.name}</b>{work.find((w) => w.id === p.id) ? "You work here" : p.desk}</span>
                <CaretRightIcon size={18} weight="bold" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
        {data?.places.length === 0 && <p>{say ? "No place with that name uses Sherlost yet." : "There are no places yet."}</p>}
        <section className="card own">
          <h2>Is your place not here?</h2>
          <p>Open a lost and found for your station, school, gym or festival. It takes two minutes, and you get a poster with a code to scan.</p>
          <Link href="/places/new" className="button button-plain">Open a place</Link>
        </section>
      </main>
    </Page>
  );
}

export type PlaceForm = { name: string; desk: string; hours: string; spots: string };
export const lines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);

export function PlaceFields({ form, onChange }: { form: PlaceForm; onChange: (f: PlaceForm) => void }) {
  return (
    <>
      <Field label="Name of the place">{(id) => <input id={id} value={form.name} onChange={(e) => onChange({ ...form, name: e.target.value })} maxLength={60} required placeholder="Riverside Station" />}</Field>
      <Field label="Where is the lost property desk?" hint="People read this when they bring or collect something.">{(id) => <input id={id} value={form.desk} onChange={(e) => onChange({ ...form, desk: e.target.value })} maxLength={140} required placeholder="Next to the ticket office" />}</Field>
      <Field label="When is it open?">{(id) => <input id={id} value={form.hours} onChange={(e) => onChange({ ...form, hours: e.target.value })} maxLength={140} placeholder="Every day, 7:00 to 22:00" />}</Field>
      <Field label="Where do people lose and find things?" hint="One spot on each line.">{(id) => <textarea id={id} rows={5} value={form.spots} onChange={(e) => onChange({ ...form, spots: e.target.value })} required placeholder={"Entrance\nWaiting room\nCafé"} />}</Field>
    </>
  );
}

export function OpenPage() {
  const { reload } = useSession();
  const [, go] = useLocation();
  const [form, set] = useState<PlaceForm>({ name: "", desk: "", hours: "", spots: "" });
  const { busy, problem, run } = useAction();
  return (
    <Page>
      <main className="narrow">
        <h1>Open a lost and found for your place</h1>
        <p>You become its manager. After this you can invite colleagues for the desk and print a poster.</p>
        <form className="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { const made = await api<Place>("/v1/places", "POST", { ...form, spots: lines(form.spots) }); await reload(); go(`/at/${made.id}/manage`); }); }}>
          <PlaceFields form={form} onChange={set} />
          <Trouble>{problem}</Trouble>
          <Button kind="main" type="submit" busy={busy}>Open it</Button>
        </form>
      </main>
    </Page>
  );
}
