import { useCallback, useEffect, useRef, useState } from "react";
import { api, configure, type Meta, type Mode, type QueryResponse } from "./api";
import { messageOf, useLoad } from "./hooks";
import { Passage } from "./Passage";
import { useRoute, type View } from "./route";
import { clearToken, saveToken, takeToken } from "./session";
import { providerLabel } from "./text";
import { applyTheme, saveTheme, type Theme } from "./theme";
import { PassageContext, type PassageRef, Problem } from "./ui";
import { Ask } from "./views/Ask";
import { Documents } from "./views/Documents";
import { Graph } from "./views/Graph";
import { Inspect } from "./views/Inspect";

const NAV: { view: View; label: string }[] = [
  { view: "ask", label: "Ask" },
  { view: "graph", label: "Graph" },
  { view: "documents", label: "Documents" },
  { view: "inspect", label: "Inspect" },
];

export function App({ initialToken, initialTheme }: { initialToken: string | null; initialTheme: Theme }) {
  const [token, setToken] = useState(initialToken);
  const [rejected, setRejected] = useState(false);
  const [theme, setTheme] = useState(initialTheme);

  const signOut = useCallback(() => {
    clearToken();
    setToken(null);
    setRejected(true);
  }, []);
  configure(token, signOut);

  // A new token link pasted into an open tab only changes the fragment.
  useEffect(() => {
    const onHash = () => {
      if (!location.hash.startsWith("#token=")) return;
      setToken(takeToken());
      setRejected(false);
      dispatchEvent(new HashChangeEvent("hashchange"));
    };
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);

  const toggleTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    applyTheme(next);
    saveTheme(next);
    setTheme(next);
  };
  const themeButton = (
    <button type="button" className="quiet" onClick={toggleTheme}>
      {theme === "dark" ? "Light theme" : "Dark theme"}
    </button>
  );

  if (!token)
    return (
      <TokenEntry
        rejected={rejected}
        themeButton={themeButton}
        onToken={(t) => {
          saveToken(t);
          setRejected(false);
          setToken(t);
        }}
      />
    );
  return <Workspace key={token} theme={theme} themeButton={themeButton} />;
}

function TokenEntry({ rejected, onToken, themeButton }: { rejected: boolean; onToken: (t: string) => void; themeButton: React.ReactNode }) {
  const [value, setValue] = useState("");
  return (
    <main className="token-entry">
      <h1>GraphRAG</h1>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) onToken(value.trim());
        }}
      >
        <label htmlFor="token">Access token</label>
        <input id="token" type="password" autoComplete="off" spellCheck={false} value={value} onChange={(e) => setValue(e.target.value)} aria-describedby="token-help" aria-invalid={rejected} autoFocus />
        <p id="token-help" className="muted">
          The server prints a link with the token when it starts. Open that link, or paste the token here. It is kept until you close this tab.
        </p>
        {rejected && <Problem message="The server did not accept that token. Copy the current one from the server window." />}
        <button type="submit" className="primary" disabled={!value.trim()}>
          Open GraphRAG
        </button>
      </form>
      {themeButton}
    </main>
  );
}

function Privacy({ meta }: { meta: Meta }) {
  if (!meta.sends_text_to_cloud)
    return (
      <p className="privacy">
        <strong>Offline.</strong> Answers are generated on this computer and no text leaves it.
      </p>
    );
  const offline = meta.provider === "offline";
  return (
    <p className="privacy cloud">
      <strong>Cloud.</strong> {offline ? "Questions and document text are sent to a cloud service for search." : `Questions and document text are sent to ${providerLabel(meta.provider)}.`}
    </p>
  );
}

export interface AskState {
  question: string;
  mode: Mode;
  useCache: boolean;
  busy: boolean;
  error: string | null;
  response: QueryResponse | null;
}

function Workspace({ theme, themeButton }: { theme: Theme; themeButton: React.ReactNode }) {
  const route = useRoute();
  const meta = useLoad("meta", api.meta);
  const [passage, setPassage] = useState<PassageRef | null>(null);
  const [ask, setAsk] = useState<AskState>({ question: "", mode: "auto", useCache: true, busy: false, error: null, response: null });
  const running = useRef<AbortController | null>(null);
  const patch = useCallback((p: Partial<AskState>) => setAsk((a) => ({ ...a, ...p })), []);

  const submit = async () => {
    const question = ask.question.trim();
    if (!question) return;
    running.current?.abort();
    const ctl = new AbortController();
    running.current = ctl;
    patch({ busy: true, error: null, response: null });
    try {
      const response = await api.query(question, ask.mode, ask.useCache, ctl.signal);
      if (running.current === ctl) patch({ response, busy: false });
    } catch (e) {
      if (running.current === ctl) patch({ busy: false, error: ctl.signal.aborted ? null : messageOf(e) });
    }
  };
  useEffect(() => () => running.current?.abort(), []);

  const label = NAV.find((n) => n.view === route.view)!.label;
  useEffect(() => {
    document.title = `${label} – GraphRAG`;
  }, [label]);

  return (
    <PassageContext.Provider value={setPassage}>
      <a
        className="skip"
        href="#main"
        onClick={(e) => {
          e.preventDefault(); // The fragment holds the route.
          document.getElementById("main")?.focus();
        }}
      >
        Skip to content
      </a>
      <header className="top">
        <div className="top-row">
          <span className="brand">GraphRAG</span>
          <nav aria-label="Views">
            {NAV.map((n) => (
              <a key={n.view} href={`#/${n.view}`} aria-current={n.view === route.view ? "page" : undefined}>
                {n.label}
              </a>
            ))}
          </nav>
          {themeButton}
        </div>
        {meta.data && <Privacy meta={meta.data} />}
      </header>
      <main id="main" tabIndex={-1} className={`view view-${route.view}`}>
        {meta.error && <Problem message={meta.error} retry={meta.reload} />}
        {meta.data && route.view === "ask" && <Ask state={ask} patch={patch} submit={submit} stop={() => running.current?.abort()} meta={meta.data} />}
        {meta.data && route.view === "graph" && <Graph meta={meta.data} params={route.params} theme={theme} />}
        {meta.data && route.view === "documents" && <Documents meta={meta.data} onChange={meta.reload} />}
        {meta.data && route.view === "inspect" && <Inspect meta={meta.data} sub={route.sub} last={ask.response} />}
      </main>
      {passage && <Passage key={`${passage.chunkId}${passage.quote ?? ""}`} passage={passage} onClose={() => setPassage(null)} />}
    </PassageContext.Provider>
  );
}
