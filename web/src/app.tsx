import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { Redirect, Route, Switch, useLocation, useSearch } from "wouter";
import { AccountPage, ConfirmPage, ForgotPage, JoinPage, ResetPage, SignInPage, SignUpPage } from "./account";
import { api, type Me } from "./api";
import { lastPlace, type Session, SessionContext, useSession } from "./data";
import { Button, Mark, Trouble } from "./parts";
import { PhonePage } from "./phone";
import { PlaceApp } from "./place";
import { ChoosePage, OpenPage } from "./places";
import { Missing, Page } from "./top";
import { PrivacyPage, WelcomePage } from "./welcome";

export function App() {
  const [me, setMe] = useState<Me>();
  const [problem, setProblem] = useState<string>();
  const reload = useCallback(async () => {
    try { setMe(await api<Me>("/v1/me")); setProblem(undefined); } catch (e) { setProblem((e as Error).message); }
  }, []);
  useEffect(() => {
    void reload();
    const out = () => void reload();
    addEventListener("signed-out", out);
    return () => removeEventListener("signed-out", out);
  }, [reload]);
  const [where] = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [where]);

  const session = useMemo<Session | null>(() => (me ? { ...me, reload } : null), [me, reload]);
  if (!session) return <div className="start">{problem ? <><Trouble>{problem}</Trouble><Button onClick={reload}>Try again</Button></> : <Mark size={56} />}</div>;
  const home = lastPlace.get(), go = new URLSearchParams(location.search).get("go"); // from the icon on the home screen of a phone
  return (
    <SessionContext value={session}>
      <Switch>
        <Route path="/">{!session.person ? <WelcomePage /> : <Redirect to={home ? `/at/${home}${go === "lost" || go === "found" ? `/${go}` : ""}` : "/places"} replace />}</Route>
        <Route path="/at/:place" nest>{({ place }) => <PlaceApp key={place} id={place} />}</Route>
        <Route path="/signin"><SignInPage /></Route>
        <Route path="/signup"><SignUpPage /></Route>
        <Route path="/forgot"><ForgotPage /></Route>
        <Route path="/reset"><ResetPage /></Route>
        <Route path="/confirm"><ConfirmPage /></Route>
        <Route path="/privacy"><PrivacyPage /></Route>
        <Route path="/phone"><PhonePage /></Route>
        <Route path="/join/:token">{({ token }) => <Private><JoinPage token={token} /></Private>}</Route>
        <Route path="/places"><Private><ChoosePage /></Private></Route>
        <Route path="/places/new"><Private><OpenPage /></Private></Route>
        <Route path="/account"><Private><AccountPage /></Private></Route>
        <Route><Page><Missing /></Page></Route>
      </Switch>
    </SessionContext>
  );
}

/** Asks people to sign in first, and brings them back here afterwards. */
function Private({ children }: { children: ReactNode }) {
  const { person } = useSession();
  const [where] = useLocation();
  const search = useSearch();
  return person ? children : <Redirect to={`/signin?then=${encodeURIComponent(where + (search ? `?${search}` : ""))}`} replace />;
}
