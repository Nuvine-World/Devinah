import { useCallback, useEffect, useState } from "react";
import { Compare } from "./features/compare/Compare.tsx";
import { SignIn, WaitlistConfirmation } from "./features/auth/SignIn.tsx";
import { Library } from "./features/library/Library.tsx";
import { PaperView } from "./features/paper/PaperView.tsx";
import { Settings } from "./features/settings/Settings.tsx";
import { Topics } from "./features/topics/Topics.tsx";
import { api, UNAUTHORIZED_EVENT } from "./lib/http.ts";
import { navigate, parseRoute } from "./lib/route.ts";
import type { Route } from "./lib/route.ts";
import type { IndexStatus, ModelSettings, Session } from "./types/api.ts";

const PROVIDER_NAME = { ollama: "Ollama", anthropic: "Claude", openai: "ChatGPT" } as const;
const SELECTION_KEY = "devinah:selected";
const LIBRARY_HOME = { view: "library", q: "", sort: "relevance", topic: null } as const;

export function modelLabel(settings: ModelSettings | null): string | null {
  if (!settings || settings.provider === "none") return null;
  const model = settings[`${settings.provider}_model`];
  return model ? `${PROVIDER_NAME[settings.provider]} · ${model}` : null;
}

function readSelection(key: string): string[] {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(key) ?? "[]");
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string").slice(0, 4) : [];
  } catch {
    return [];
  }
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [bootError, setBootError] = useState("");
  const [route, setRoute] = useState<Route>(() => parseRoute(location.hash));

  useEffect(() => {
    const onHash = () => setRoute(parseRoute(location.hash));
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api<Session>("/api/auth/session").then(setSession).catch((reason: unknown) => {
      setBootError(reason instanceof Error ? reason.message : "Cannot reach the backend.");
    });
    const signedOut = () => {
      navigate(LIBRARY_HOME);
      setSession((current) => (current ? { ...current, user: null } : current));
    };
    addEventListener(UNAUTHORIZED_EVENT, signedOut);
    return () => removeEventListener(UNAUTHORIZED_EVENT, signedOut);
  }, []);

  async function signOut() {
    await api("/api/auth/logout", { method: "POST" });
    navigate(LIBRARY_HOME);
    setSession((current) => (current ? { ...current, user: null } : current));
  }

  if (bootError) {
    return <div className="boot"><p className="error">{bootError}</p>
      <p className="small" style={{ marginTop: 8 }}>Start the backend (see README, step 5), then reload.</p></div>;
  }
  if (!session) return <p className="boot">Loading…</p>;
  if (!session.user) {
    if (route.view === "waitlist") return <WaitlistConfirmation />;
    return <SignIn session={session} onSignedIn={(name) => setSession({ ...session, user: { username: name } })} />;
  }

  return <Workspace key={session.user.username} username={session.user.username}
    route={route.view === "waitlist" ? LIBRARY_HOME : route} onSignOut={signOut} />;
}

function Workspace({ username, route, onSignOut }: {
  username: string; route: Exclude<Route, { view: "waitlist" }>; onSignOut: () => Promise<void>;
}) {
  const selectionKey = `${SELECTION_KEY}:${username}`;
  const [model, setModel] = useState<ModelSettings | null>(null);
  const [selected, setSelected] = useState<string[]>(() => readSelection(selectionKey));
  const [index, setIndex] = useState<IndexStatus | null>(null);
  const [signOutError, setSignOutError] = useState("");

  useEffect(() => {
    api<ModelSettings>("/api/settings/model").then(setModel).catch(() => setModel(null));
    api<IndexStatus>("/api/library/status").then(setIndex).catch(() => undefined);
  }, []);

  useEffect(() => {
    try {
      sessionStorage.setItem(selectionKey, JSON.stringify(selected));
    } catch {
      // Private browsing can block storage; selection then lasts for this page only.
    }
  }, [selected, selectionKey]);

  const toggle = useCallback((id: string) => {
    setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id].slice(0, 4)));
  }, []);

  function signOut() {
    setSignOutError("");
    void onSignOut().catch(() => setSignOutError("Could not sign out. Try again."));
  }

  const label = modelLabel(model);
  const current = route.view;
  return <div className="shell">
    <aside className="rail">
      <a className="wordmark" href="#/library"><strong>Devinah</strong><span>Reading room</span></a>
      <nav aria-label="Main">
        <a href="#/library" aria-current={current === "library" || current === "paper" ? "page" : undefined}>
          Library {index && <span className="count">{index.total}</span>}</a>
        <a href="#/topics" aria-current={current === "topics" ? "page" : undefined}>Topics</a>
        <a href={selected.length ? `#/compare?ids=${selected.join(",")}` : "#/compare"} aria-current={current === "compare" ? "page" : undefined}>
          Compare {selected.length > 0 && <span className="count">{selected.length}</span>}</a>
        <a href="#/settings" aria-current={current === "settings" ? "page" : undefined}>Profile settings</a>
      </nav>
      <footer>
        <div>Model</div>
        <div className="model">{label ?? "None · NLP only"}</div>
        <div className="who"><span>{username}</span><button className="link" onClick={signOut}>Sign out</button></div>
        {signOutError && <p className="error" role="alert">{signOutError}</p>}
      </footer>
    </aside>
    <main>
      {route.view === "library" && <Library q={route.q} sort={route.sort} topic={route.topic} selected={selected}
        onToggle={toggle} onClear={() => setSelected([])} onIndexed={setIndex}
        onCompare={() => navigate({ view: "compare", ids: selected })} />}
      {route.view === "paper" && <PaperView id={route.id} tab={route.tab} page={route.page} model={label} />}
      {route.view === "compare" && <Compare ids={route.ids.length ? route.ids : selected} model={label}
        onClear={() => { setSelected([]); navigate({ view: "compare", ids: [] }); }} />}
      {route.view === "topics" && <Topics />}
      {route.view === "settings" && <Settings username={username} onSaved={setModel} onSignOut={signOut} />}
    </main>
  </div>;
}
