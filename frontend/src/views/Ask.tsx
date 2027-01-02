import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { MODES, type Meta, type Mode } from "../api";
import type { Chat } from "../chat";
import { retention, titleFrom } from "../conversation";
import { useMedia } from "../hooks";
import { MODE_INFO } from "../modes";
import { count, providerLabel } from "../text";
import { reducedMotion } from "../theme";
import { Dialog, Loading, Problem } from "../ui";
import { Library } from "./Library";
import { TurnItem } from "./Turn";

export function Ask({ chat, meta }: { chat: Chat; meta: Meta }) {
  const wide = useMedia("(min-width: 901px)");
  const [sheet, setSheet] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  useNewestInView(chat, transcript);

  const startNew = () => {
    setSheet(false);
    chat.startNew();
    requestAnimationFrame(() => input.current?.focus()); // after a closing sheet has given focus back
  };
  const { turns, pending } = chat;
  // A conversation is named after its first question, which then needs no second heading above it.
  const first = turns[0]?.question ?? pending?.question;
  const repeated = first !== undefined && chat.title === titleFrom(first);
  const blank = !turns.length && !pending && !chat.loading && !chat.loadError;
  return (
    <div className="ask">
      {wide ? (
        <aside className="ask-side" aria-label="Conversations">
          <Library chat={chat} meta={meta} onNew={startNew} />
        </aside>
      ) : (
        sheet && (
          <Dialog title="Conversations" onClose={() => setSheet(false)}>
            <Library chat={chat} meta={meta} onNew={startNew} onOpen={() => setSheet(false)} />
          </Dialog>
        )
      )}
      <div className="chat" id="chat" tabIndex={-1}>
        <div className="chat-head">
          <h1 className={repeated ? "sr-only" : undefined}>{chat.id ? chat.title || "Conversation" : "Ask your documents a question"}</h1>
          {!wide && (
            <p className="chat-actions">
              <button type="button" onClick={() => setSheet(true)}>
                Conversations
              </button>
              {!blank && (
                <button type="button" onClick={startNew}>
                  New conversation
                </button>
              )}
            </p>
          )}
        </div>
        {chat.loading && <Loading what="the conversation" />}
        {chat.loadError && <Problem message={chat.loadError} retry={chat.reopen} />}
        {blank && <Intro meta={meta} />}
        <div className="transcript" ref={transcript}>
          {turns.map((t) => (
            <TurnItem key={t.id} t={t} facts={chat.facts.data?.facts ?? []} onOption={(text) => void chat.submit(text)} />
          ))}
          {pending && (
            <article className="turn" aria-label="Question being answered">
              <h2 className="asked">{pending.question}</h2>
              <p className="working">Searching the documents and checking quotes…</p>
            </article>
          )}
        </div>
        {chat.error && <Problem message={chat.error.message} retry={() => void chat.submit(chat.error!.question)} />}
        {chat.stopped && (
          <p className="muted" role="status">
            Stopped. {chat.stopped === "conversation" && "If the server had already started, the answer may still be there when you open this conversation again."}
          </p>
        )}
        {/* Only the newest reply goes here, so that earlier turns are never read out again. */}
        <div className="sr-only" role="log" aria-live="polite" aria-label="Newest reply">
          {chat.announcement && <p key={`${turns.length}${chat.announcement}`}>{chat.announcement}</p>}
        </div>
        <Composer chat={chat} meta={meta} input={input} />
      </div>
    </div>
  );
}

/** Shows the start of the newest turn without moving the keyboard focus. */
function useNewestInView({ id, turns, pending, loading }: Chat, transcript: React.RefObject<HTMLDivElement | null>) {
  const total = turns.length + (pending ? 1 : 0);
  const before = useRef({ id, total: 0, asking: false });
  useLayoutEffect(() => {
    const was = before.current;
    before.current = { id, total, asking: !!pending };
    const newest = transcript.current?.lastElementChild;
    if (loading || !newest || total < was.total) return;
    const answered = was.asking && !pending;
    if (!answered && total === was.total) return;
    const top = newest.getBoundingClientRect().top;
    if (answered && (top < -8 || top > innerHeight)) return; // the reader has scrolled somewhere else
    const behavior = was.total === 0 || reducedMotion() ? "auto" : "smooth";
    if (total === 1) scrollTo({ top: 0, behavior });
    else newest.scrollIntoView({ block: "start", behavior });
  }, [id, total, pending, loading, transcript]);
}

function Intro({ meta }: { meta: Meta }) {
  return (
    <section className="intro">
      {meta.counts.documents === 0 ? (
        <p>
          There are no documents yet. <a href="#/documents">Add documents</a> to start.
        </p>
      ) : (
        <p>
          Searching {count(meta.counts.documents, "document")}, with {count(meta.counts.entities, "named entity", "named entities")} and {count(meta.counts.assertions, "relationship")} found in them. Follow-up questions can refer to earlier ones.
        </p>
      )}
      <h2>How to read an answer</h2>
      <ReadingKey />
    </section>
  );
}

const ReadingKey = () => (
  <dl className="key">
    <div>
      <dt>
        <span className="claim explicit">Solid line</span>
      </dt>
      <dd>A source says this directly.</dd>
    </div>
    <div>
      <dt>
        <span className="claim inferred">Dashed line</span>
      </dt>
      <dd>Worked out by combining sources. No single source says it.</dd>
    </div>
    <div>
      <dt>
        <mark>Highlighter</mark>
      </dt>
      <dd>Words copied from a document.</dd>
    </div>
    <div>
      <dt>
        <span className="tag tag-dispute">Sources disagree</span>
      </dt>
      <dd>Documents give different answers. Both are shown.</dd>
    </div>
  </dl>
);

function Composer({ chat, meta, input }: { chat: Chat; meta: Meta; input: React.RefObject<HTMLTextAreaElement | null> }) {
  const { draft, edit } = chat;
  const busy = !!chat.pending;
  const dock = useRef<HTMLDivElement>(null);
  const note = useId();
  useDock(dock);
  return (
    <div className="dock" ref={dock}>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          // One button for both, so that it keeps the focus when it changes.
          if (busy) chat.stop();
          else void chat.submit();
        }}
      >
        <label htmlFor="question" className="sr-only">
          Your question
        </label>
        <textarea
          id="question"
          ref={input}
          rows={1}
          maxLength={2000}
          enterKeyHint="send"
          placeholder={chat.turns.length ? "Ask a follow-up" : "Ask a question"}
          value={draft.text}
          onChange={(e) => edit({ text: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void chat.submit();
            }
          }}
          aria-describedby={`question-help ${note}`}
        />
        <p id="question-help" className="sr-only">
          Press Enter to ask, or Shift and Enter for a new line.
        </p>
        <button type="submit" className={busy ? undefined : "primary"} aria-disabled={!busy && !draft.text.trim()}>
          {busy ? "Stop" : "Ask"}
        </button>
      </form>
      <div className="composer-foot">
        <details className="method">
          <summary>Search method: {MODE_INFO[draft.mode].label}</summary>
          <div className="method-body">
            <div className="field">
              <label htmlFor="mode" className="sr-only">
                Search method
              </label>
              <select id="mode" value={draft.mode} onChange={(e) => edit({ mode: e.target.value as Mode })} aria-describedby="mode-help">
                {MODES.map((m) => (
                  <option key={m} value={m}>
                    {MODE_INFO[m].label}
                  </option>
                ))}
              </select>
            </div>
            <p id="mode-help" className="muted">
              {MODE_INFO[draft.mode].help}
            </p>
            <label className="check">
              <input type="checkbox" checked={draft.useCache} onChange={(e) => edit({ useCache: e.target.checked })} />
              Reuse saved results
            </label>
          </div>
        </details>
        <label className="check">
          <input type="checkbox" checked={draft.single} onChange={(e) => edit({ single: e.target.checked })} />
          Single question
        </label>
        <p id={note} className="muted">
          {meta.sends_text_to_cloud && (
            <>
              <strong>Cloud.</strong> Messages are sent to {meta.provider === "offline" ? "a cloud service for search" : providerLabel(meta.provider)}.{" "}
            </>
          )}
          {draft.single ? "This question will not be added to a conversation, and earlier questions are not used." : retention(meta)}
        </p>
      </div>
    </div>
  );
}

/** Tells the page how tall the composer is, and how much of the window an on-screen keyboard covers. */
function useDock(dock: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    const root = document.documentElement.style;
    const form = dock.current!.querySelector("form")!;
    // In a short window only the form stays in place, and the dock has no box of its own.
    const size = new ResizeObserver(() => root.setProperty("--dock", `${dock.current?.offsetHeight || form.offsetHeight}px`));
    size.observe(dock.current!);
    size.observe(form);
    const view = window.visualViewport;
    const keyboard = () => {
      // Android shrinks the page itself (see index.html). iOS only shrinks the visual viewport, as does pinch zoom, which is left alone.
      const covered = view && view.scale < 1.01 ? Math.max(0, innerHeight - view.height - view.offsetTop) : 0;
      root.setProperty("--keyboard", `${Math.round(covered)}px`);
    };
    view?.addEventListener("resize", keyboard);
    view?.addEventListener("scroll", keyboard);
    return () => {
      size.disconnect();
      view?.removeEventListener("resize", keyboard);
      view?.removeEventListener("scroll", keyboard);
      root.removeProperty("--dock");
      root.removeProperty("--keyboard");
    };
  }, [dock]);
}
