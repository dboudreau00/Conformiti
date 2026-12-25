import { useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence } from "framer-motion";
import api, { cookieMode, isAuthed, loadAuthConfig, logout, renewSession, session, tokenAccount } from "./api/client.js";
import ErrorBoundary, { ChromeFallback } from "./components/ErrorBoundary.jsx";
import { Backlight } from "./components/layout/Backlight.jsx";
import { NotForAuditors } from "./components/layout/NotForAuditors.jsx";
import { PanelTransition } from "./components/layout/PanelTransition.jsx";
import { SideMenu } from "./components/layout/SideMenu.jsx";
import { SkipLink } from "./components/layout/SkipLink.jsx";
import { TopBar } from "./components/layout/TopBar.jsx";
import { Loading, LoadError } from "./components/ui/Panel.jsx";
import { openToAuditor } from "./nav.js";
import { ShellContext } from "./shell.js";
import Login from "./pages/Login.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Controls from "./pages/Controls.jsx";
import Documents from "./pages/Documents.jsx";
import Analytics from "./pages/Analytics.jsx";
import Account from "./pages/Account.jsx";
import UserAudit from "./pages/UserAudit.jsx";
import Packages from "./pages/Packages.jsx";
import AuditLog from "./pages/AuditLog.jsx";
import Meetings from "./pages/Meetings.jsx";
import Groups from "./pages/Groups.jsx";
import Jira from "./pages/Jira.jsx";
import Risks from "./pages/Risks.jsx";
import Users from "./pages/Users.jsx";
import Vendors from "./pages/Vendors.jsx";
import Responsibilities from "./pages/Responsibilities.jsx";
import Questionnaire from "./pages/Questionnaire.jsx";

/** Before the shell exists: the auth config or the session is still being asked for. */
function Waiting() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-bg">
      <Loading />
    </div>
  );
}

function Protected({ me, setMe }) {
  const nav = useNavigate();
  const location = useLocation();
  const [health, setHealth] = useState(null);
  const [counts, setCounts] = useState({});
  // null while the answer is unknown. In header mode localStorage answers
  // synchronously; in cookie mode the credential is invisible to script, so
  // the server is the only authority and the answer is a round trip. Rendering
  // the shell during that window would fire every page's queries as an
  // anonymous user and fill the console with 401s.
  const [signedIn, setSignedIn] = useState(() => (cookieMode() ? null : isAuthed()));
  // Whether /users/me/ has answered, or failed. Who is signed in decides what
  // a page may ask for, so no routed page is drawn before then.
  const [meKnown, setMeKnown] = useState(!!me);
  // Bumped to ask /users/me/ again after it failed.
  const [meTry, setMeTry] = useState(0);
  // Cookie mode: the session question got no answer (no response, or a 5xx). That is not "signed out".
  const [unreachable, setUnreachable] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      if (cookieMode() && signedIn === null) {
        let noAnswer = false;
        const state = await session().catch((ex) => {
          noAnswer = !ex?.response || ex.response.status >= 500;
          return { authenticated: false };
        });
        if (!alive) return;
        let authenticated = !!state.authenticated;
        // The 60-minute access cookie lapses long before the 7-day refresh cookie. The probe cannot see that cookie,
        // so a reload would show sign-in; trade it for a new session first.
        if (!authenticated) {
          authenticated = await renewSession();
          if (!alive) return;
        }
        if (!authenticated && noAnswer) {
          setUnreachable(true);
          return;
        }
        setSignedIn(authenticated);
        if (!authenticated) return;
      } else if (!cookieMode() && !isAuthed()) {
        setSignedIn(false);
        return;
      } else if (signedIn === false) {
        // Already answered no. Falling through would fetch /users/me/ as an
        // anonymous user on the way to the login screen.
        return;
      }
      if (!me) {
        const r = await api.get("/users/me/").catch(() => null);
        if (!alive) return;
        if (r) setMe(r.data);
        // A failed answer still lets the pages draw: each shows its own
        // refusal, as before, rather than nothing at all.
        setMeKnown(true);
      }
    })();
    return () => { alive = false; };
  }, [me, signedIn, meTry]);

  // Everything below waits for `me`. Firing before the session is confirmed
  // would put three 401s on the console for anyone opening a protected route
  // signed out, and in cookie mode the confirmation is a round trip, so
  // there is a real window in which to do it.
  useEffect(() => {
    if (!me) return;
    api.get("/health/").then((r) => setHealth(r.data)).catch(() => {});
  }, [me]);

  // Nav badges: controls in progress, live risks, open access reviews.
  const refreshCounts = useCallback(() => {
    if (!me) return;
    if (me?.capabilities?.auditor) return;  // the API refuses these requests for auditors
    api.get("/analytics/summary/").then((r) => {
      const s = r.data;
      setCounts((c) => ({ ...c, controls: s.controls?.by_status?.in_progress || 0, risks: s.risks?.open || 0 }));
    }).catch(() => {});
    if (me?.capabilities?.manage_users || me?.capabilities?.auditor) {
      api.get("/access-reviews/?status=open").then((r) => {
        const n = r.data.count ?? (r.data.results || r.data).length;
        setCounts((c) => ({ ...c, reviews: n }));
      }).catch(() => {});
    }
  }, [me]);

  useEffect(() => { refreshCounts(); }, [refreshCounts, location.pathname]);

  const retryMe = () => {
    setUnreachable(false);
    setMeKnown(false);
    setMeTry((n) => n + 1);
  };

  async function signOut() {
    await logout();
    // Order matters: clearing `me` re-runs the session effect, so the shell
    // has to already know the answer is no or it will fetch on the way out.
    setSignedIn(false);
    setMe(null);
    nav("/login");
  }

  if (unreachable) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg px-4">
        <LoadError what="Your account" onRetry={retryMe} />
      </div>
    );
  }
  if (signedIn === null) return <Waiting />;   // still asking
  if (!signedIn) return <Navigate to="/login" replace />;

  // A page waits for the session before it is drawn and asks for anything.
  // An external auditor at an address the menu never offers them (typed, or
  // an old bookmark) then sees one plain notice: the API refuses the request
  // either way, and the page used to show that refusal twice under a Try
  // again that could not succeed.
  const page = (path, element) => {
    if (!me && !meKnown) return <PanelTransition><Loading /></PanelTransition>;
    return me?.capabilities?.auditor && !openToAuditor(path) ? <NotForAuditors /> : element;
  };

  return (
    <ShellContext.Provider value={{ me, health, counts, refreshCounts }}>
      {/* isolate: the backlight sits at z-index -1, above this wrapper's own background and below everything in it. */}
      <div className="relative isolate min-h-screen w-full bg-bg">
        <Backlight />
        <SkipLink />
        <ErrorBoundary fallback={<ChromeFallback />}>
          <TopBar onSignOut={signOut} />
        </ErrorBoundary>
        <div className="flex items-start">
          <ErrorBoundary fallback={null}>
            <SideMenu />
          </ErrorBoundary>
          <div className="min-w-0 flex-1">
            <ErrorBoundary>
              <AnimatePresence mode="wait" initial={false}>
                <Routes location={location} key={location.pathname}>
                  {/* The dashboard reads the whole program (analytics,
                      frameworks), which an external auditor may not: send
                      them to the packages issued to them instead. */}
                  <Route path="/" element={me?.capabilities?.auditor
                    ? <Navigate to="/packages" replace />
                    : !me && meKnown
                      ? <PanelTransition><LoadError what="Your account" onRetry={retryMe} /></PanelTransition>
                      : <Dashboard me={me} />} />
                  <Route path="/analytics" element={page("/analytics", <Analytics me={me} />)} />
                  <Route path="/controls" element={page("/controls", <Controls me={me} />)} />
                  <Route path="/documents" element={page("/documents", <Documents me={me} />)} />
                  <Route path="/users" element={page("/users", <Users me={me} />)} />
                  <Route path="/user-audit" element={page("/user-audit", <UserAudit me={me} />)} />
                  <Route path="/packages" element={page("/packages", <Packages me={me} />)} />
                  <Route path="/audit-log" element={page("/audit-log", <AuditLog me={me} />)} />
                  <Route path="/meetings" element={page("/meetings", <Meetings me={me} />)} />
                  <Route path="/groups" element={page("/groups", <Groups me={me} />)} />
                  <Route path="/risks" element={page("/risks", <Risks me={me} />)} />
                  <Route path="/jira" element={page("/jira", <Jira me={me} />)} />
                  <Route path="/vendors" element={page("/vendors", <Vendors me={me} />)} />
                  <Route path="/responsibilities" element={page("/responsibilities", <Responsibilities me={me} />)} />
                  <Route path="/settings" element={page("/settings", <Account me={me} onUpdate={setMe} />)} />
                  {/* Routes from earlier releases */}
                  <Route path="/account" element={<Navigate to="/settings" replace />} />
                  <Route path="/audit" element={<Navigate to="/audit-log" replace />} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </AnimatePresence>
            </ErrorBoundary>
          </div>
        </div>
      </div>
    </ShellContext.Provider>
  );
}

export default function App() {
  const [me, setMe] = useState(null);
  const [booted, setBooted] = useState(false);

  // Which transport is live decides how every later request is made, so it has
  // to be known before the first one goes out.
  useEffect(() => {
    loadAuthConfig().finally(() => setBooted(true));
  }, []);

  // Another tab can change what this one works as: the workspace an administrator switched to, or the person signed
  // in. Both are read from storage the tabs share at every request, so this tab would go on showing one workspace
  // and one name while its saves land in another. It starts over instead, and shows what is true.
  useEffect(() => {
    if (!me) return undefined;
    const startOver = () => window.location.reload();
    function onStorage(e) {
      if (e.key === "workspace" && e.newValue !== e.oldValue) startOver();
      if (e.key === "access" && !cookieMode() && tokenAccount(e.newValue) !== String(me.id)) startOver();
    }
    // The cookie transport keeps nothing in storage to watch: ask who the session belongs to when the tab is looked
    // at again.
    function onShown() {
      if (document.visibilityState !== "visible" || !cookieMode()) return;
      session().then((s) => { if (s?.authenticated && s.username !== me.username) startOver(); }).catch(() => {});
    }
    window.addEventListener("storage", onStorage);
    document.addEventListener("visibilitychange", onShown);
    return () => {
      window.removeEventListener("storage", onStorage);
      document.removeEventListener("visibilitychange", onShown);
    };
  }, [me]);

  if (!booted) return <Waiting />;
  return (
    <Routes>
      <Route path="/login" element={<Login onDone={setMe} />} />
      {/* The vendor's questionnaire: reached from an emailed link, no account. */}
      <Route path="/questionnaire/:token" element={<Questionnaire />} />
      <Route path="/*" element={<Protected me={me} setMe={setMe} />} />
    </Routes>
  );
}
