import { type DragEvent, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { api, type DocumentRow, type Job, type Meta } from "../api";
import { messageOf, useDebounced, useLoad } from "../hooks";
import { bytes, count, duration, humanize, place, sentence, when } from "../text";
import { Dialog, Loading, Problem } from "../ui";

const MAX_FILES = 20;
const active = (j: Job) => j.status === "queued" || j.status === "running";

export function Documents({ meta, onChange, onDeleted }: { meta: Meta; onChange: () => void; onDeleted: (documentId: string) => void }) {
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const docs = useLoad(`q:${term}`, (s) => api.documents(term, s));
  const jobs = useLoad("jobs", api.jobs);
  const [notice, setNotice] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [deleting, setDeleting] = useState<DocumentRow | null>(null);
  const [reading, setReading] = useState<DocumentRow | null>(null);

  const list = jobs.data?.jobs ?? [];
  const busy = list.filter(active).length;
  const { reload: reloadJobs } = jobs;
  const { reload: reloadDocs } = docs;
  useEffect(() => {
    if (!busy) return;
    const t = setTimeout(reloadJobs, 1000);
    return () => clearTimeout(t);
  }, [busy, jobs.data, reloadJobs]);

  // Refresh the list and the header counts each time a job finishes.
  const previous = useRef(busy);
  useEffect(() => {
    if (busy < previous.current) {
      reloadDocs();
      onChange();
    }
    previous.current = busy;
  }, [busy, reloadDocs, onChange]);

  const act = async (work: () => Promise<unknown>, done: string) => {
    setProblem(null);
    setNotice(null);
    try {
      await work();
      setNotice(done);
    } catch (e) {
      setProblem(messageOf(e));
    }
    reloadJobs();
    reloadDocs();
  };

  return (
    <div className="documents">
      <div className="docs-side">
        <Upload groups={meta.principal.groups} onUpload={(files, group) => act(() => api.upload(files, group), `${count(files.length, "file")} received.`)} />
        <div role="status">{notice && <p>{notice}</p>}</div>
        {problem && <Problem message={problem} />}
        {jobs.error && <Problem message={jobs.error} retry={jobs.reload} />}
        <Jobs jobs={list} />
      </div>
      <section className="docs-main">
        <div className="docs-head">
          <h1 ref={heading} tabIndex={-1}>
            Documents
          </h1>
          <div className="field">
            <label htmlFor="doc-q">Search by name</label>
            <input id="doc-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        {docs.error && <Problem message={docs.error} retry={docs.reload} />}
        {!docs.data && docs.loading && <Loading what="documents" />}
        {docs.data?.documents.length === 0 && <p className="empty">{term ? `No document matches “${term}”.` : "No documents yet. Add files to build the graph and ask questions."}</p>}
        <ul className="doc-list">
          {docs.data?.documents.map((d) => (
            <li key={d.id}>
              <div>
                <h2>
                  <button type="button" className="link" onClick={() => setReading(d)}>
                    {d.title || d.filename}
                  </button>
                </h2>
                <p className="muted">
                  {d.filename}, {bytes(d.size_bytes)}
                </p>
                <p className="facts">
                  <span>{count(d.chunk_count, "passage")}</span>
                  <span>{count(d.entity_count, "entity", "entities")}</span>
                  <span>{count(d.assertion_count, "relationship")}</span>
                  <span>Access: {d.access_group}</span>
                  {d.doc_date && <span>Dated {d.doc_date}</span>}
                  <span>Updated {when(d.updated_at)}</span>
                </p>
                {d.warnings.length > 0 && (
                  <details className="warnings">
                    <summary>{count(d.warnings.length, "warning")} from reading this file</summary>
                    <ul>
                      {d.warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
              <div className="doc-actions">
                <button type="button" aria-label={`Re-index ${d.title || d.filename}`} onClick={() => void act(() => api.reindex(d.id), `Re-indexing ${d.title || d.filename}.`)}>
                  Re-index
                </button>
                <button type="button" aria-label={`Delete ${d.title || d.filename}`} className="danger" onClick={() => setDeleting(d)}>
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      </section>
      {deleting && (
        <DeleteDialog
          doc={deleting}
          onClose={() => setDeleting(null)}
          onDelete={async () => {
            await api.deleteDocument(deleting.id);
            onDeleted(deleting.id);
            flushSync(() => setDeleting(null)); // nothing behind an open dialog can take the focus
            heading.current?.focus(); // the button that opened the dialog goes away with the document
            setNotice(`Deleted ${deleting.title || deleting.filename}.`);
            reloadJobs();
            reloadDocs();
            onChange();
          }}
        />
      )}
      {reading && <Reader doc={reading} onClose={() => setReading(null)} />}
    </div>
  );
}

function Upload({ groups, onUpload }: { groups: string[]; onUpload: (files: File[], group: string) => Promise<void> }) {
  const [group, setGroup] = useState(groups[0] ?? "default");
  const [over, setOver] = useState(false);
  const [sending, setSending] = useState(false);
  const [tooMany, setTooMany] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const send = async (files: File[]) => {
    setTooMany(files.length > MAX_FILES);
    if (!files.length || files.length > MAX_FILES || sending) return;
    setSending(true);
    await onUpload(files, group);
    setSending(false);
  };
  const drag = (e: DragEvent, on: boolean) => {
    e.preventDefault();
    setOver(on);
  };

  return (
    <section
      className={`upload ${over ? "over" : ""}`}
      onDragOver={(e) => drag(e, true)}
      onDragLeave={(e) => drag(e, false)}
      onDrop={(e) => {
        drag(e, false);
        void send([...e.dataTransfer.files]);
      }}
    >
      <h2>Add documents</h2>
      <p className="muted">Drop files here or choose them. Up to {MAX_FILES} at a time.</p>
      <div className="field">
        <label htmlFor="group">Who can read them</label>
        <select id="group" value={group} onChange={(e) => setGroup(e.target.value)}>
          {(groups.length ? groups : ["default"]).map((g) => (
            <option key={g}>{g}</option>
          ))}
        </select>
      </div>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        onChange={(e) => {
          void send([...(e.target.files ?? [])]);
          e.target.value = "";
        }}
      />
      <button type="button" className="primary" disabled={sending} onClick={() => input.current?.click()}>
        {sending ? "Sending…" : "Choose files"}
      </button>
      {tooMany && <Problem message={`Choose ${MAX_FILES} files or fewer at a time.`} />}
    </section>
  );
}

const JOB_STATUS: Record<Job["status"], string> = { queued: "Waiting", running: "Working", done: "Done", failed: "Failed", skipped: "Skipped" };
const JOB_KIND: Record<string, string> = { ingest: "Add", delete: "Delete", reindex: "Re-index" };

function Jobs({ jobs }: { jobs: Job[] }) {
  const [all, setAll] = useState(false);
  if (!jobs.length) return null;
  const order = [...jobs].sort((a, b) => Number(active(b)) - Number(active(a)) || b.created_at.localeCompare(a.created_at));
  const shown = all ? order : order.slice(0, 6);
  return (
    <section className="jobs">
      <h2>Activity</h2>
      <ul>
        {shown.map((j) => {
          const name = j.filename ?? "Document";
          const timings = Object.entries(j.detail.timings_ms ?? {});
          return (
            <li key={j.id}>
              <p className="job-line">
                <span className="job-name">{name}</span>
                <span className={j.status === "failed" ? "tag tag-dispute" : "muted"}>{JOB_STATUS[j.status]}</span>
              </p>
              <p className="muted">
                {JOB_KIND[j.kind] ?? sentence(humanize(j.kind))}
                {active(j) && j.stage && `, step: ${humanize(j.stage)}`}
                {j.status === "failed" && j.stage && `, stopped at: ${humanize(j.stage)}`}
              </p>
              {j.status === "running" && <progress value={j.progress} max={1} aria-label={`Progress for ${name}`} />}
              {j.error && <p className={j.status === "failed" ? "error-text" : undefined}>{j.error}</p>}
              {timings.length > 0 && !active(j) && (
                <details>
                  <summary>Time per step</summary>
                  <ul className="timings">
                    {timings.map(([stage, ms]) => (
                      <li key={stage}>
                        {sentence(humanize(stage))} <span className="muted">{duration(ms)}{j.detail.cache_hits?.[stage] ? `, ${j.detail.cache_hits[stage]} reused` : ""}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </li>
          );
        })}
      </ul>
      {order.length > 6 && (
        <button type="button" className="link" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${order.length}`}
        </button>
      )}
    </section>
  );
}

function DeleteDialog({ doc, onClose, onDelete }: { doc: DocumentRow; onClose: () => void; onDelete: () => Promise<void> }) {
  const preview = useLoad(doc.id, (s) => api.deletionPreview(doc.id, s));
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const p = preview.data;
  return (
    <Dialog title="Delete this document?" variant="box" onClose={onClose}>
      <p>
        <strong>{doc.title || doc.filename}</strong> will be removed from this computer’s index. This cannot be undone.
      </p>
      {preview.loading && <Loading what="what else will be removed" />}
      {preview.error && <Problem message={preview.error} retry={preview.reload} />}
      {p && (
        <table className="preview">
          <thead>
            <tr>
              <td />
              <th scope="col">Removed</th>
              <th scope="col">Kept</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Entities</th>
              <td>{p.entities_removed}</td>
              <td>{p.entities_kept}</td>
            </tr>
            <tr>
              <th scope="row">Relationships</th>
              <td>{p.assertions_removed}</td>
              <td>{p.assertions_kept}</td>
            </tr>
          </tbody>
        </table>
      )}
      {p && <p className="muted">Kept items are also supported by other documents.</p>}
      {error && <Problem message={error} />}
      <div className="dialog-actions">
        <button type="button" onClick={onClose}>
          Keep document
        </button>
        <button
          type="button"
          className="danger solid"
          disabled={working || preview.loading}
          onClick={async () => {
            setWorking(true);
            try {
              await onDelete();
            } catch (e) {
              setError(messageOf(e));
              setWorking(false);
            }
          }}
        >
          Delete document
        </button>
      </div>
    </Dialog>
  );
}

function Reader({ doc, onClose }: { doc: DocumentRow; onClose: () => void }) {
  const { data, error, loading, reload } = useLoad(doc.id, (s) => api.document(doc.id, s));
  return (
    <Dialog title={doc.title || doc.filename} onClose={onClose}>
      <p className="muted">The text as it was read from the file, in passages. Neighbouring passages can overlap.</p>
      {loading && <Loading what="the text" />}
      {error && <Problem message={error} retry={reload} />}
      {data?.chunks.map((c) => (
        <section key={c.id} className="reader-chunk">
          {place(c) && <h3>{sentence(place(c))}</h3>}
          <p className={`source-text ${c.kind === "code" || c.kind === "table" ? "fixed" : ""}`}>{c.text}</p>
        </section>
      ))}
    </Dialog>
  );
}
