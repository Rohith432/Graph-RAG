import { type ReactNode, useRef, useState } from "react";
import { api, type Conversation, type Meta } from "../api";
import type { Chat } from "../chat";
import { retention } from "../conversation";
import { messageOf } from "../hooks";
import { day } from "../text";
import { Dialog, Loading, Problem } from "../ui";

/** The list of conversations. `onOpen` is set when it is shown in a sheet that has to close. */
export function Library({ chat, meta, onNew, onOpen }: { chat: Chat; meta: Meta; onNew: () => void; onOpen?: () => void }) {
  const [renaming, setRenaming] = useState<Conversation | null>(null);
  const [deleting, setDeleting] = useState<Conversation | null>(null);
  const [data, setData] = useState(false);
  const [notice, setNotice] = useState("");
  const create = useRef<HTMLButtonElement>(null);
  const { data: loaded, error, loading, reload } = chat.list;
  return (
    <div className="library">
      <button type="button" ref={create} onClick={onNew}>
        New conversation
      </button>
      <p role="status" className="muted">
        {notice}
      </p>
      <nav aria-label="Conversation list" className="library-list">
        {error && <Problem message={error} retry={reload} />}
        {!loaded && loading && <Loading what="conversations" />}
        {loaded?.conversations.length === 0 && <p className="muted">No conversations yet. The first question starts one.</p>}
        <ul>
          {loaded?.conversations.map((c) => {
            const title = c.title || "Untitled conversation";
            return (
              <li key={c.id} className={c.id === chat.id ? "current" : undefined}>
                <a href={`#/ask/${encodeURIComponent(c.id)}`} aria-current={c.id === chat.id ? "page" : undefined} onClick={onOpen}>
                  {title}
                </a>
                <div className="library-row">
                  <span className="muted">{day(c.updated_at)}</span>
                  <span className="library-actions">
                    <button type="button" className="link" aria-label={`Rename ${title}`} onClick={() => setRenaming(c)}>
                      Rename
                    </button>
                    <button type="button" className="link" aria-label={`Delete ${title}`} onClick={() => setDeleting(c)}>
                      Delete
                    </button>
                  </span>
                </div>
              </li>
            );
          })}
        </ul>
      </nav>
      <button type="button" onClick={() => setData(true)}>
        Remembered and your data
      </button>

      {renaming && (
        <Rename
          conversation={renaming}
          onClose={() => setRenaming(null)}
          onSave={async (title) => {
            await chat.rename(renaming.id, title);
            setRenaming(null);
            setNotice("Renamed.");
          }}
        />
      )}
      {deleting && (
        <Confirm
          title="Delete this conversation?"
          keep="Keep it"
          action="Delete conversation"
          onClose={() => setDeleting(null)}
          onConfirm={async () => {
            await chat.remove(deleting.id);
            setDeleting(null);
            setNotice("Conversation deleted.");
            requestAnimationFrame(() => create.current?.focus()); // the button that opened the dialog is gone
          }}
        >
          <p>
            “{deleting.title || "Untitled conversation"}” and its answers will be deleted. Your documents and the things you asked me to remember stay.
          </p>
        </Confirm>
      )}
      {data && <YourData chat={chat} meta={meta} onClose={() => setData(false)} />}
    </div>
  );
}

function Rename({ conversation, onClose, onSave }: { conversation: Conversation; onClose: () => void; onSave: (title: string) => Promise<void> }) {
  const [title, setTitle] = useState(conversation.title);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Dialog title="Rename conversation" variant="box" onClose={onClose}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (title.trim()) onSave(title.trim()).catch((err) => setProblem(messageOf(err)));
        }}
      >
        <div className="field">
          <label htmlFor="conversation-title">Name</label>
          <input id="conversation-title" value={title} maxLength={200} autoComplete="off" onChange={(e) => setTitle(e.target.value)} />
        </div>
        {problem && <Problem message={problem} />}
        <div className="dialog-actions">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={!title.trim()}>
            Rename
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function Confirm({ title, keep, action, children, onClose, onConfirm }: { title: string; keep: string; action: string; children: ReactNode; onClose: () => void; onConfirm: () => Promise<void> }) {
  const [problem, setProblem] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  return (
    <Dialog title={title} variant="box" onClose={onClose}>
      {children}
      {problem && <Problem message={problem} />}
      <div className="dialog-actions">
        <button type="button" onClick={onClose}>
          {keep}
        </button>
        <button
          type="button"
          className="danger solid"
          disabled={working}
          onClick={() => {
            setWorking(true);
            onConfirm().catch((e) => {
              setProblem(messageOf(e));
              setWorking(false);
            });
          }}
        >
          {action}
        </button>
      </div>
    </Dialog>
  );
}

function YourData({ chat, meta, onClose }: { chat: Chat; meta: Meta; onClose: () => void }) {
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const { data, error, loading, reload } = chat.facts;
  const act = async (work: () => Promise<unknown>, done: string) => {
    setProblem(null);
    setNotice("");
    try {
      await work();
      setNotice(done);
    } catch (e) {
      setProblem(messageOf(e));
    }
  };
  return (
    <Dialog title="Remembered and your data" onClose={onClose}>
      <p role="status">{notice}</p>
      {problem && <Problem message={problem} />}
      <section className="stack">
        <h3 ref={heading} tabIndex={-1}>
          Remembered
        </h3>
        <p className="muted">Only what you asked me to remember, for example “remember that my team is Platform”. It helps to understand your questions and is never evidence for an answer.</p>
        {error && <Problem message={error} retry={reload} />}
        {!data && loading && <Loading what="remembered facts" />}
        {data?.facts.length === 0 && <p>Nothing is remembered.</p>}
        {!!data?.facts.length && (
          <ul className="facts-list">
            {data.facts.map((f) => (
              <li key={f.id}>
                <div>
                  <p>{f.text}</p>
                  <p className="muted">
                    You told me on {day(f.created_at)}
                    {f.expires_at && `, deleted on ${day(f.expires_at)}`}
                  </p>
                </div>
                <button
                  type="button"
                  aria-label={`Delete: ${f.text}`}
                  onClick={() => {
                    heading.current?.focus();
                    void act(() => chat.removeFact(f.id), "Deleted.");
                  }}
                >
                  Delete
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="stack">
        <h3>Your conversations</h3>
        <p className="muted">{retention(meta)}</p>
        <div className="data-actions">
          <button type="button" onClick={() => void act(async () => save(await api.exportConversations()), "Exported. The file is in your downloads.")}>
            Export as JSON
          </button>
          <button type="button" className="danger" onClick={() => setConfirm(true)}>
            Delete all conversations and remembered facts
          </button>
        </div>
      </section>
      {confirm && (
        <Confirm
          title="Delete all conversations and remembered facts?"
          keep="Keep them"
          action="Delete everything"
          onClose={() => setConfirm(false)}
          onConfirm={async () => {
            await chat.removeAll();
            setConfirm(false);
            setNotice("All conversations and remembered facts are deleted.");
          }}
        >
          <p>This cannot be undone. Your documents and the graph stay.</p>
        </Confirm>
      )}
    </Dialog>
  );
}

function save(data: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `graphrag-conversations-${new Date().toISOString().slice(0, 10)}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
