import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Mode, type QueryResponse } from "./api";
import { fromResponse, fromTurn, mergeTurns, spoken, titleFrom, type TurnView, withoutDocument } from "./conversation";
import { messageOf, useLoad } from "./hooks";
import type { Route } from "./route";
import { count } from "./text";

interface State {
  id: string | null; // null until the first question of a new conversation is sent
  title: string;
  turns: TurnView[];
  loading: boolean;
  loadError: string | null;
  pending: { question: string; single: boolean } | null;
  error: { message: string; question: string } | null;
  stopped: "single" | "conversation" | null;
  announcement: string;
}
interface Draft {
  text: string;
  mode: Mode;
  useCache: boolean;
  single: boolean;
}
const EMPTY: State = { id: null, title: "", turns: [], loading: false, loadError: null, pending: null, error: null, stopped: null, announcement: "" };

const onAskPage = () => /^#?(\/ask.*)?$/.test(location.hash);

/** The conversation on screen. Its id is in the address (`#/ask/<id>`), so reload and the back button work. */
export function useChat(route: Route) {
  const [state, setState] = useState(EMPTY);
  const [draft, setDraft] = useState<Draft>({ text: "", mode: "auto", useCache: true, single: false });
  const list = useLoad("conversations", api.conversations);
  const facts = useLoad("facts", api.facts);
  const current = useRef<string | null>(null);
  const running = useRef<AbortController | null>(null);
  const loader = useRef<AbortController | null>(null);
  const responses = useRef(new Map<string, QueryResponse>());
  const singles = useRef(0);
  const patch = useCallback((p: Partial<State>) => setState((s) => ({ ...s, ...p })), []);
  const edit = useCallback((p: Partial<Draft>) => setDraft((d) => ({ ...d, ...p })), []);

  const load = useCallback(async (id: string, first: boolean) => {
    loader.current?.abort();
    const ctl = new AbortController();
    loader.current = ctl;
    try {
      const { conversation, turns } = await api.conversation(id, ctl.signal);
      if (ctl.signal.aborted) return;
      for (const t of turns) if (t.withheld) responses.current.delete(t.id);
      const stored = turns.map((t) => fromTurn(t, responses.current.get(t.id)));
      setState((s) => ({
        ...s,
        title: conversation.title,
        turns: mergeTurns(s.turns, stored),
        loading: false,
        loadError: null,
        announcement: first ? `Opened ${conversation.title || "conversation"}, ${count(turns.length, "question")}.` : s.announcement,
      }));
    } catch (e) {
      // Nothing may stay on the page that the server would no longer show.
      if (!ctl.signal.aborted) setState((s) => ({ ...s, turns: s.turns.filter((t) => !t.kept), loading: false, loadError: messageOf(e) }));
    }
  }, []);

  const open = useCallback(
    (id: string | null) => {
      running.current?.abort();
      running.current = null;
      loader.current?.abort();
      current.current = id;
      setState({ ...EMPTY, id, loading: id !== null });
      if (id) void load(id, true);
    },
    [load],
  );

  // Coming back to this view reads the turns again: a document may have been deleted in the meantime.
  useEffect(() => {
    if (route.view !== "ask") return;
    if (route.sub !== current.current) open(route.sub);
    else if (route.sub && !running.current) void load(route.sub, false);
  }, [route.view, route.sub, open, load]);
  useEffect(
    () => () => {
      running.current?.abort();
      loader.current?.abort();
    },
    [],
  );

  const startNew = useCallback(() => {
    open(null);
    if (onAskPage()) location.hash = "#/ask";
  }, [open]);

  const submit = async (text = draft.text) => {
    const question = text.trim();
    if (!question || state.pending || state.loading) return;
    loader.current?.abort();
    const ctl = new AbortController();
    running.current = ctl;
    const mine = () => running.current === ctl;
    const { mode, useCache, single } = draft;
    patch({ pending: { question, single }, error: null, stopped: null, announcement: "Searching the documents and checking quotes." });
    setDraft((d) => (d.text.trim() === question ? { ...d, text: "" } : d));
    try {
      if (!single && !current.current) {
        const made = await api.createConversation(titleFrom(question), ctl.signal);
        if (!mine()) return;
        current.current = made.id;
        patch({ id: made.id, title: made.title });
        if (onAskPage()) location.replace(`#/ask/${encodeURIComponent(made.id)}`);
      }
      const response = await api.query(question, mode, useCache, single ? null : current.current, ctl.signal);
      if (!mine()) return;
      const turn = fromResponse(question, response, `single-${++singles.current}`);
      if (turn.kept) responses.current.set(turn.id, response);
      setState((s) => ({ ...s, turns: [...s.turns, turn], pending: null, announcement: spoken(turn) }));
      if (turn.intent?.gate === "remember" || turn.intent?.gate === "forget") facts.reload();
    } catch (e) {
      if (!mine()) return;
      patch({ pending: null, error: ctl.signal.aborted ? null : { message: messageOf(e), question }, stopped: ctl.signal.aborted ? (single ? "single" : "conversation") : null, announcement: "" });
      setDraft((d) => (d.text ? d : { ...d, text: question }));
    } finally {
      if (mine()) running.current = null;
      if (!single) list.reload();
    }
  };

  const reloadList = list.reload;
  const reloadFacts = facts.reload;
  const forgetDocument = useCallback((documentId: string) => {
    for (const [id, r] of responses.current) {
      const [seen] = withoutDocument([fromResponse("", r, id)], documentId);
      if (seen!.withheld) responses.current.delete(id);
    }
    setState((s) => ({ ...s, turns: withoutDocument(s.turns, documentId) }));
  }, []);

  return {
    ...state,
    draft,
    edit,
    list,
    facts,
    submit,
    stop: () => running.current?.abort(),
    reopen: () => current.current && open(current.current),
    startNew,
    forgetDocument,
    rename: async (id: string, title: string) => {
      const { title: saved } = await api.renameConversation(id, title);
      if (current.current === id) patch({ title: saved });
      reloadList();
    },
    remove: async (id: string) => {
      await api.deleteConversation(id);
      for (const [turn, r] of responses.current) if (r.turn?.conversation_id === id) responses.current.delete(turn);
      if (current.current === id) startNew();
      reloadList();
    },
    removeFact: async (id: string) => {
      await api.deleteFact(id);
      reloadFacts();
    },
    removeAll: async () => {
      await api.deleteAllConversations();
      responses.current.clear();
      startNew();
      reloadList();
      reloadFacts();
    },
  };
}
export type Chat = ReturnType<typeof useChat>;
