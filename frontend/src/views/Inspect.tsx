import { type ReactNode, useState } from "react";
import { api, type Meta, type QueryResponse, type UsageRow } from "../api";
import { type TurnView, understanding, wasSearched } from "../conversation";
import { messageOf, useLoad } from "../hooks";
import { graphLink } from "../route";
import { bytes, cost, count, duration, humanize, legLabel, num, percent, providerLabel, sentence } from "../text";
import { allSteps, detailPairs, pipeline, type PipelineRow } from "../trace";
import { Dialog, Loading, Problem } from "../ui";
import { ConflictItem, EntityLink } from "./Turn";

const TABS = [
  { id: "pipeline", label: "Questions" },
  { id: "cache", label: "Saved results", admin: true },
  { id: "usage", label: "Token usage", admin: true }, // totals cover every user's documents
  { id: "conflicts", label: "Conflicts" },
  { id: "communities", label: "Communities" },
];

export function Inspect({ meta, sub, turns, turnId }: { meta: Meta; sub: string | null; turns: TurnView[]; turnId: string | null }) {
  const tabs = TABS.filter((t) => meta.principal.is_admin || !t.admin);
  const tab = tabs.find((t) => t.id === sub) ?? tabs[0]!;
  return (
    <div className="inspect">
      <nav className="subnav" aria-label="Inspect">
        {tabs.map((t) => (
          <a key={t.id} href={`#/inspect/${t.id}`} aria-current={t.id === tab.id ? "page" : undefined}>
            {t.label}
          </a>
        ))}
      </nav>
      <section>
        <h1>{tab.label}</h1>
        {tab.id === "pipeline" && <Pipeline turns={turns} turnId={turnId} />}
        {tab.id === "cache" && <Cache admin={meta.principal.is_admin} />}
        {tab.id === "usage" && <UsagePanel meta={meta} />}
        {tab.id === "conflicts" && <ConflictsPanel />}
        {tab.id === "communities" && <Communities />}
      </section>
    </div>
  );
}

const CACHE_TEXT = { hit: "reused a saved result", partial: "partly reused", miss: "computed new" };

function Pipeline({ turns, turnId }: { turns: TurnView[]; turnId: string | null }) {
  const turn = turns.find((t) => t.id === turnId) ?? turns.at(-1);
  if (!turn)
    return (
      <p className="empty">
        Nothing to show yet. <a href="#/ask">Ask a question</a>, or open a conversation, then come back to see how it was answered.
      </p>
    );
  const rows = understanding(turn);
  return (
    <>
      <div className="field turn-choice">
        <label htmlFor="turn">Question</label>
        <select id="turn" value={turn.id} onChange={(e) => location.replace(`#/inspect/pipeline?${new URLSearchParams({ turn: e.target.value })}`)}>
          {turns.map((t, i) => (
            <option key={t.id} value={t.id}>
              {i + 1}. {t.question}
            </option>
          ))}
        </select>
      </div>
      {rows.length > 0 && (
        <section className="understood">
          <h2>How it was understood</h2>
          <dl>
            {rows.map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {turn.response ? (
        <Steps last={turn.response} question={turn.question} searched={wasSearched(turn)} />
      ) : (
        wasSearched(turn) && <p className="empty">The search steps and times are only kept until the page is reloaded. Ask the question again to see them.</p>
      )}
    </>
  );
}

function Steps({ last, question, searched }: { last: QueryResponse; question: string; searched: boolean }) {
  // Without a search only the steps that ran are worth a line.
  const rows = pipeline(allSteps(last)).filter((r) => searched || r.steps.length || r.id === "question");
  const longest = Math.max(...rows.map((r) => r.ms ?? 0), 0.001);
  return (
    <>
      <p>
        Total time {duration(last.total_ms)}. {!searched ? "The documents were not searched for this message." : last.answer_cache_hit ? "The whole answer came from saved results, so most steps did not run again." : "The answer was worked out for this question."}
      </p>
      <ol className="pipeline">
        {rows.map((row) => (
          <li key={row.id}>
            <div className="stage-head">
              <h2>{row.title}</h2>
              {row.ms !== null && <span className="stage-ms">{duration(row.ms)}</span>}
              {row.cache && <span className="muted">{CACHE_TEXT[row.cache]}</span>}
            </div>
            {row.ms !== null && (
              <div className="bar" aria-hidden="true">
                <span style={{ width: `${Math.max(0.5, (row.ms / longest) * 100)}%` }} />
              </div>
            )}
            <div className="stage-body">{row.id === "question" ? <p>{question}</p> : outcome(row, last)}</div>
            {row.steps.length > 0 && (
              <details>
                <summary>{count(row.steps.length, "recorded step")}</summary>
                <dl className="steps">
                  {row.steps.map((s, i) => (
                    <div key={i}>
                      <dt>
                        {sentence(humanize(s.stage))}, {duration(s.ms)}
                      </dt>
                      {detailPairs(s.detail).map(([k, v]) => (
                        <dd key={k}>
                          {humanize(k)}: {v}
                        </dd>
                      ))}
                    </div>
                  ))}
                </dl>
              </details>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}

function outcome(row: PipelineRow, { answer, retrieval: r, usage }: QueryResponse): ReactNode {
  switch (row.id) {
    case "entities":
      return r.entities.length ? (
        <ul>
          {r.entities.map((l) => (
            <li key={l.entity.id}>
              “{l.matched_text}” matched <EntityLink id={l.entity.id} name={l.entity.name} type={l.entity.type} /> <span className="muted">{MATCH[l.method]}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p>No known entity was named in the question.</p>
      );
    case "retrieval": {
      const legs = new Map<string, number>();
      for (const c of r.chunks) for (const leg of Object.keys(c.sources)) legs.set(legLabel(leg), (legs.get(legLabel(leg)) ?? 0) + 1);
      return <p>{legs.size ? [...legs].map(([l, n]) => `${sentence(l)} found ${count(n, "of the kept passages", "of the kept passages")}`).join(". ") : "No passage was found"}.</p>;
    }
    case "structure":
      return (
        <p>
          {count(r.paths.length, "path")} between entities, {count(r.communities.length, "community", "communities")}.
        </p>
      );
    case "evidence":
      return (
        <p>
          {count(r.chunks.length, "passage")} and {count(r.assertions.length, "relationship")} kept.
          {r.top_dense_score !== null && ` Best meaning match ${r.top_dense_score.toFixed(2)} of 1.`}
          {r.term_coverage !== null && ` The best passages contain ${percent(r.term_coverage)} of the question’s key words.`}
        </p>
      );
    case "context":
      return row.ms === null ? <p>Not timed separately.</p> : null;
    case "generation":
      return (
        <p>
          {answer.generator.startsWith("offline") ? "Written offline from sentences in the documents." : `Written by ${answer.generator}.`}
          {usage.length > 0 && ` ${num(usage.reduce((s, u) => s + u.input_tokens + u.cached_tokens + u.cache_write_tokens, 0))} tokens read, ${num(usage.reduce((s, u) => s + u.output_tokens, 0))} written.`}
        </p>
      );
    case "citations":
      return (
        <p>
          {count(answer.citations.length, "quote")} confirmed in the source text. {count(answer.dropped_claims, "statement")} dropped.
        </p>
      );
    case "answer":
      return <p>{answer.abstained ? "No answer given: not enough evidence." : `${count(answer.claims.filter((c) => c.kind === "explicit").length, "statement")} from sources, ${answer.claims.filter((c) => c.kind === "inferred").length} inferred.`}</p>;
    default:
      return null;
  }
}
const MATCH = { exact: "by exact name", alias: "by another name", fuzzy: "by similar spelling", embedding: "by similar meaning" };

function Cache({ admin }: { admin: boolean }) {
  const stats = useLoad("cache", api.cacheStats);
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const clear = async (stage?: string) => {
    setConfirm(false);
    setProblem(null);
    setMessage(null);
    try {
      const { removed } = await api.clearCache(stage);
      setMessage(`Cleared ${count(removed, "saved result")}${stage ? ` from ${humanize(stage)}` : ""}.`);
      stats.reload();
    } catch (e) {
      setProblem(messageOf(e));
    }
  };
  const rows = Object.entries(stats.data ?? {});
  return (
    <>
      <p>Work that has been done once is saved and reused when the same input comes back. Clearing it is safe: it is worked out again when needed.</p>
      {stats.error && <Problem message={stats.error} retry={stats.reload} />}
      {problem && <Problem message={problem} />}
      <div role="status">{message && <p>{message}</p>}</div>
      {!stats.data && stats.loading && <Loading what="saved results" />}
      {stats.data && rows.length === 0 && <p className="empty">Nothing is saved yet.</p>}
      {rows.length > 0 && (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Saved results per step">
          <table>
            <thead>
              <tr>
                <th scope="col">Step</th>
                <th scope="col">Saved</th>
                <th scope="col">Size</th>
                <th scope="col">Reused</th>
                <th scope="col">Computed</th>
                <th scope="col">Reuse rate</th>
                <th scope="col">Time saved</th>
                <th scope="col">Model calls avoided</th>
                {admin && (
                  <th scope="col">
                    <span className="sr-only">Clear</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map(([stage, s]) => (
                <tr key={stage}>
                  <th scope="row">{sentence(humanize(stage))}</th>
                  <td>{num(s.entries)}</td>
                  <td>{bytes(s.bytes)}</td>
                  <td>{num(s.hits)}</td>
                  <td>{num(s.misses)}</td>
                  <td>{s.hits + s.misses ? percent(s.hit_rate) : "–"}</td>
                  <td>{duration(s.saved_ms)}</td>
                  <td>{num(s.avoided_llm_calls)}</td>
                  {admin && (
                    <td>
                      <button type="button" aria-label={`Clear ${humanize(stage)}`} disabled={!s.entries} onClick={() => void clear(stage)}>
                        Clear
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {admin ? (
        rows.length > 0 && (
          <button type="button" className="danger" onClick={() => setConfirm(true)}>
            Clear everything
          </button>
        )
      ) : (
        <p className="muted">Only an administrator can clear saved results.</p>
      )}
      {confirm && (
        <Dialog title="Clear all saved results?" variant="box" onClose={() => setConfirm(false)}>
          <p>Your documents and the graph stay. The next questions and uploads take longer, and may use paid model calls again if a cloud provider is set.</p>
          <div className="dialog-actions">
            <button type="button" onClick={() => setConfirm(false)}>
              Keep them
            </button>
            <button type="button" className="danger solid" onClick={() => void clear()}>
              Clear everything
            </button>
          </div>
        </Dialog>
      )}
    </>
  );
}

function UsageTable({ rows, by, caption }: { rows: UsageRow[]; by: (r: UsageRow) => string; caption: string }) {
  if (!rows.length) return null;
  return (
    <div className="table-scroll" tabIndex={0} role="region" aria-label={caption}>
      <table>
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Read, new</th>
            <th scope="col">Read, from provider cache</th>
            <th scope="col">Written to provider cache</th>
            <th scope="col">Generated</th>
            <th scope="col">Cost</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <th scope="row">{by(r)}</th>
              <td>{num(r.input_tokens)}</td>
              <td>{num(r.cached_tokens)}</td>
              <td>{num(r.cache_write_tokens)}</td>
              <td>{num(r.output_tokens)}</td>
              <td>{cost(r.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function UsagePanel({ meta }: { meta: Meta }) {
  const { data, error, loading, reload } = useLoad("usage", api.usage);
  if (error) return <Problem message={error} retry={reload} />;
  if (!data) return loading ? <Loading what="token usage" /> : null;
  const none = !data.by_model.length && !data.by_task.length;
  return (
    <>
      <p>Tokens are the word pieces a language model reads and writes. Providers charge by them.</p>
      {none ? (
        <p className="empty">{meta.provider === "offline" ? "No language model has been used. Answers are generated offline." : "No language model calls yet."}</p>
      ) : (
        <>
          <UsageTable caption="All use" rows={[data.totals]} by={() => "Total"} />
          <UsageTable caption="By model" rows={data.by_model} by={(r) => [r.provider && providerLabel(r.provider), r.model].filter(Boolean).join(" ")} />
          <UsageTable caption="By task" rows={data.by_task} by={(r) => sentence(humanize(r.task ?? "unknown"))} />
        </>
      )}
    </>
  );
}

function ConflictsPanel() {
  const { data, error, loading, reload } = useLoad("conflicts", api.conflicts);
  if (error) return <Problem message={error} retry={reload} />;
  if (!data) return loading ? <Loading what="conflicts" /> : null;
  if (!data.conflicts.length) return <p className="empty">No documents disagree with each other about a relationship.</p>;
  return (
    <>
      <p>Places where documents give different answers to the same thing. None is chosen for you.</p>
      {data.conflicts.map((c) => (
        <ConflictItem key={c.id} c={c} />
      ))}
    </>
  );
}

function Communities() {
  const { data, error, loading, reload } = useLoad("communities", api.communities);
  const [level, setLevel] = useState<number | null>(null);
  if (error) return <Problem message={error} retry={reload} />;
  if (!data) return loading ? <Loading what="communities" /> : null;
  if (!data.communities.length) return <p className="empty">No communities yet. They appear when documents state enough relationships.</p>;
  const levels = [...new Set(data.communities.map((c) => c.level))].sort((a, b) => a - b);
  const shown = data.communities.filter((c) => c.level === (level ?? levels[0]));
  return (
    <>
      <p>A community is a group of entities that are linked to each other more than to the rest.</p>
      {levels.length > 1 && (
        <div className="field">
          <label htmlFor="level">Level of detail</label>
          <select id="level" value={level ?? levels[0]} onChange={(e) => setLevel(Number(e.target.value))}>
            {levels.map((l, i) => (
              <option key={l} value={l}>
                Level {l}
                {i === 0 ? " (broadest)" : ""}
              </option>
            ))}
          </select>
        </div>
      )}
      <ul className="communities">
        {shown.map((c) => (
          <li key={c.id}>
            <h2>
              <a href={graphLink({ community: c.id })}>{c.title}</a>
            </h2>
            <p>{c.summary}</p>
            <p className="facts">
              <span>{count(c.size, "entity", "entities")}</span>
              <span>{c.summary_kind === "llm" ? "Summary written by a language model" : "Summary made of sentences from the documents"}</span>
            </p>
          </li>
        ))}
      </ul>
    </>
  );
}
