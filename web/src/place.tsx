import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Link, Redirect, Route, Switch, useLocation } from "wouter";
import type { FrontDoor } from "./api";
import { type Here, isStaff, lastPlace, type News, PlaceContext, useData, useLive, useSession } from "./data";
import { DeskPage } from "./desk";
import { FoundPage } from "./found";
import { Guide } from "./guide";
import { LostPage, ReportPage } from "./lost";
import { ManagePage, PosterPage } from "./manage";
import { MinePage } from "./mine";
import { NumbersPage } from "./numbers";
import { DeskFacts, StartPanels } from "./panels";
import { Button, Mark } from "./parts";
import { count, ShelfPage } from "./shelf";
import { Foot, Missing, Page, Top } from "./top";

/** Everything that belongs to one place. Its address is on the poster: /at/riverside-station */
export function PlaceApp({ id }: { id: string }) {
  const { person } = useSession();
  const { data, problem, reload } = useData<FrontDoor>(`/v1/places/${id}?as=${person?.id ?? ""}`);
  const [toast, setToast] = useState<{ text: string; to: string }>();
  const [where, go] = useLocation();
  useEffect(() => { if (data) lastPlace.set(id); }, [id, data]);
  useEffect(() => { window.scrollTo(0, 0); }, [where]);
  useLive(person && data ? `/v1/${id}/live?as=${person.id}` : null, (n: News) => {
    if (n.news === "match" && n.report && !location.pathname.endsWith(n.report)) setToast({ text: "Something on the shelf looks like yours.", to: `/lost/${n.report}` });
    if (n.news === "approved") setToast({ text: "Your claim is approved. You can collect it.", to: "/mine" });
  });
  const here = useMemo<Here | null>(() => (data ? { org: data, role: data.role ?? "member", reload } : null), [data, reload]);

  if (!here || !data) {
    if (!problem) return <div className="start"><Mark size={56} /></div>;
    return <Page><main className="narrow"><h1>We do not know this place</h1><p>{problem}</p><Link href="~/places" className="button button-main" onClick={() => lastPlace.set(null)}>Choose a place</Link></main></Page>;
  }
  if (!person) return where === "/" ? <Door place={data} /> : <Redirect to={`~/signin?then=${encodeURIComponent(location.pathname + location.search)}`} replace />;

  const staff = isStaff(here.role), manager = here.role === "manager";
  const pages = [["/", "Shelf"], ["/mine", "My things"], staff && ["/desk", "Desk"], manager && ["/numbers", "Numbers"], manager && ["/manage", "Manage"]].filter((p): p is [string, string] => !!p);
  const guard = (allowed: boolean, page: ReactNode) => allowed ? page : <main className="narrow"><h1>This page is for the team</h1><p>Ask a manager of {data.name} for an invitation.</p></main>;
  return (
    <PlaceContext value={here}>
      <Top place={data} pages={pages} />
      <Guide />
      <Switch>
        <Route path="/"><ShelfPage /></Route>
        <Route path="/found"><FoundPage /></Route>
        <Route path="/lost"><LostPage /></Route>
        <Route path="/lost/:id">{({ id }) => <ReportPage id={id} />}</Route>
        <Route path="/mine"><MinePage /></Route>
        <Route path="/desk">{guard(staff, <DeskPage />)}</Route>
        <Route path="/numbers">{guard(manager, <NumbersPage />)}</Route>
        <Route path="/manage">{guard(manager, <ManagePage />)}</Route>
        <Route path="/poster">{guard(staff, <PosterPage />)}</Route>
        <Route><Missing /></Route>
      </Switch>
      <Foot />
      {toast && (
        <div className="toast" role="status">
          <span>{toast.text}</span>
          <Button kind="call" onClick={() => { go(toast.to); setToast(undefined); }}>Show me</Button>
          <button type="button" className="link" onClick={() => setToast(undefined)}>Later</button>
        </div>
      )}
    </PlaceContext>
  );
}

/** What somebody sees who scans the poster and has not signed in yet. */
function Door({ place }: { place: FrontDoor }) {
  const next = (path: string) => `~/signin?then=${encodeURIComponent(`/at/${place.id}${path}`)}`;
  return (
    <>
      <Top place={place} />
      <main className="door">
        <h1>Lost and found at {place.name}</h1>
        <p className="lead">{count(place.waiting)} here. Sign in to look for yours, or to hand something in.</p>
        <StartPanels lost={next("/lost")} found={next("/found")} />
        <DeskFacts place={place} />
      </main>
      <Foot />
    </>
  );
}
