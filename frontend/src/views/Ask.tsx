import type { Answer, Assertion, Conflict, GraphPath, Meta, Mode, QueryResponse, ScoredChunk } from "../api";
import { MODES } from "../api";
import type { AskState } from "../App";
import { graphLink } from "../route";
import { count, duration, hopForward, humanize, legLabel, place, predicate, segmentAnswer, sentence, splitCitations } from "../text";
import { AssertionFacts, EvidenceItem, Problem, Quote, Statement, TypeMark, useOpenPassage } from "../ui";

const MODE_INFO: Record<Mode, { label: string; help: string }> = {
  auto: { label: "Auto", help: "Picks a method from the wording of the question." },
  local: { label: "Local", help: "For facts about a named person, organization or thing." },
  global: { label: "Global", help: "For themes across all documents. Uses groups of related entities." },
  multi_hop: { label: "Multi-hop", help: "For questions that connect several facts. Follows relationships step by step." },
  hybrid: { label: "Hybrid baseline", help: "Keyword and meaning search combined, without the graph. Useful for comparison." },
  vector: { label: "Vector", help: "Finds passages with a similar meaning. No graph." },
  keyword: { label: "Keyword", help: "Finds passages that share words with the question. No graph." },
};
const modeLabel = (m: string) => MODE_INFO[m as Mode]?.label ?? sentence(humanize(m));

interface Props {
  state: AskState;
  patch: (p: Partial<AskState>) => void;
  submit: () => void;
  stop: () => void;
  meta: Meta;
}

export function Ask({ state, patch, submit, stop, meta }: Props) {
  const { response, busy } = state;
  const empty = meta.counts.documents === 0;
  return (
    <>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <h1>
          <label htmlFor="question">Ask your documents a question</label>
        </h1>
        <textarea
          id="question"
          rows={2}
          maxLength={2000}
          value={state.question}
          onChange={(e) => patch({ question: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          aria-describedby="question-help"
        />
        <p id="question-help" className="sr-only">
          Press Enter to ask, or Shift and Enter for a new line.
        </p>
        <div className="composer-row">
          <div className="field">
            <label htmlFor="mode">Search method</label>
            <select id="mode" value={state.mode} onChange={(e) => patch({ mode: e.target.value as Mode })} aria-describedby="mode-help">
              {MODES.map((m) => (
                <option key={m} value={m}>
                  {MODE_INFO[m].label}
                </option>
              ))}
            </select>
          </div>
          <p id="mode-help" className="muted">
            {MODE_INFO[state.mode].help}
          </p>
          <label className="check">
            <input type="checkbox" checked={state.useCache} onChange={(e) => patch({ useCache: e.target.checked })} />
            Reuse saved results
          </label>
          {busy ? (
            <button type="button" onClick={stop}>
              Stop
            </button>
          ) : (
            <button type="submit" className="primary" disabled={!state.question.trim()}>
              Ask
            </button>
          )}
        </div>
      </form>

      <div aria-live="polite">{busy && <p className="working">Searching the documents and checking quotes…</p>}</div>
      {state.error && <Problem message={state.error} retry={submit} />}
      {response && <Result r={response} asked={state.mode} />}
      {!response && !busy && !state.error && (
        <section className="intro">
          {empty ? (
            <p>
              There are no documents yet. <a href="#/documents">Add documents</a> to start.
            </p>
          ) : (
            <p>
              Searching {count(meta.counts.documents, "document")}, with {count(meta.counts.entities, "named entity", "named entities")} and {count(meta.counts.assertions, "relationship")} found in them.
            </p>
          )}
          <h2>How to read an answer</h2>
          <ReadingKey />
        </section>
      )}
    </>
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

function Result({ r, asked }: { r: QueryResponse; asked: Mode }) {
  const { answer, retrieval } = r;
  const offline = answer.generator.startsWith("offline");
  return (
    <article className="result" aria-label="Answer">
      <h2 className="asked">{answer.question}</h2>
      <div className="reading">
        <div className="reading-main">
          {answer.abstained ? <Abstained answer={answer} near={retrieval.chunks.length} /> : <AnswerText answer={answer} />}
          {answer.dropped_claims > 0 && <p className="muted">{count(answer.dropped_claims, "statement was", "statements were")} left out because the quoted source could not be confirmed.</p>}
          <p className="byline">
            {sentence(modeLabel(retrieval.mode))} search{asked === "auto" && ", chosen automatically"}. {offline ? "Written offline from sentences in the documents" : `Written by ${answer.generator}`} in {duration(r.total_ms)}
            {r.answer_cache_hit && ", reusing a saved answer"}. <a href="#/inspect/pipeline">See each step</a>
          </p>
        </div>
        {answer.citations.length > 0 && <Sources answer={answer} />}
      </div>
      {answer.conflicts.length > 0 && <Conflicts conflicts={answer.conflicts} />}
      {retrieval.paths.length > 0 && <Paths paths={retrieval.paths} />}
      {retrieval.chunks.length > 0 && <Passages chunks={retrieval.chunks} />}
    </article>
  );
}

function CitedText({ text, answer }: { text: string; answer: Answer }) {
  const open = useOpenPassage();
  const byN = new Map(answer.citations.map((c) => [c.n, c]));
  return splitCitations(text, new Set(byN.keys())).map((p, i) => {
    if (p.type === "text") return <span key={i}>{p.text}</span>;
    const c = byN.get(p.n)!;
    return (
      <button key={i} type="button" className="cite" aria-label={`Source ${c.n}: ${c.document_title}`} onClick={() => open({ chunkId: c.chunk_id, quote: c.quote })}>
        {c.n}
      </button>
    );
  });
}

function AnswerText({ answer }: { answer: Answer }) {
  const { segments, unplaced } = segmentAnswer(answer.text, answer.claims);
  return (
    <>
      <div className="answer">
        {segments.map((s, i) =>
          s.kind ? (
            <span key={i} className={`claim ${s.kind}`}>
              <CitedText text={s.text} answer={answer} />
              {s.kind === "inferred" && <span className="tag">Inferred</span>}
            </span>
          ) : (
            <CitedText key={i} text={s.text} answer={answer} />
          ),
        )}
      </div>
      {unplaced.length > 0 && (
        <>
          <h3>Statements behind this answer</h3>
          <ul className="claims">
            {unplaced.map((c, i) => (
              <li key={i}>
                <span className={`claim ${c.kind}`}>{c.text}</span> <CitedText text={c.citations.map((n) => `[${n}]`).join("")} answer={answer} /> <span className="tag">{c.kind === "inferred" ? "Inferred" : "Stated in a source"}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function Abstained({ answer, near }: { answer: Answer; near: number }) {
  return (
    <div className="abstained">
      <p className="abstained-title">The documents do not contain enough to answer this.</p>
      {(answer.abstain_reason || answer.text) && <p>{answer.abstain_reason || answer.text}</p>}
      <p className="muted">{near ? "The closest passages are listed below. " : ""}Try naming the person, organization or document you mean, or add a document that covers it.</p>
    </div>
  );
}

function Sources({ answer }: { answer: Answer }) {
  const open = useOpenPassage();
  return (
    <aside className="sources" aria-label="Sources">
      <ol>
        {answer.citations.map((c) => (
          <li key={c.n} value={c.n}>
            <span className="source-n" aria-hidden="true">
              {c.n}
            </span>
            <div>
              <button type="button" className="link" onClick={() => open({ chunkId: c.chunk_id, quote: c.quote })}>
                {c.document_title}
              </button>
              {place(c) && <p className="muted">{sentence(place(c))}</p>}
              <Quote>{c.quote}</Quote>
            </div>
          </li>
        ))}
      </ol>
    </aside>
  );
}

export function ConflictItem({ c }: { c: Conflict }) {
  return (
    <section className="conflict">
      <p>{c.reason}</p>
      <div className="sides">
        {c.assertions.map((a) => (
          <div key={a.id} className="side">
            <p>
              <Statement a={a} />
            </p>
            <AssertionFacts a={{ ...a, status: a.status === "disputed" ? "active" : a.status }} />
            {a.evidence.map((e) => (
              <EvidenceItem key={e.id} e={e} />
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

const Conflicts = ({ conflicts }: { conflicts: Conflict[] }) => (
  <section className="block">
    <h3>
      <span className="tag tag-dispute">Sources disagree</span>
    </h3>
    {conflicts.map((c) => (
      <ConflictItem key={c.id} c={c} />
    ))}
  </section>
);

const Paths = ({ paths }: { paths: GraphPath[] }) => (
  <section className="block">
    <h3>How the facts connect</h3>
    <p className="muted">Each step is a relationship stated in a document.</p>
    <div className="paths">
      {paths.map((p, i) => (
        <ol key={i} className="path" aria-label={p.entities.join(", then ")}>
          {p.entities.map((name, j) => (
            <li key={j}>
              <a className="stop" href={graphLink({ entity: p.entity_ids[j]! })}>
                {name}
              </a>
              {p.assertions[j] && <Hop a={p.assertions[j]} forward={hopForward(p, j)} />}
            </li>
          ))}
        </ol>
      ))}
    </div>
  </section>
);

const Hop = ({ a, forward }: { a: Assertion; forward: boolean }) => (
  <div className="hop">
    <p className="rel">{forward ? predicate(a) : `${a.subject} ${predicate(a)} ${a.object}`}</p>
    {a.evidence.slice(0, 2).map((e) => (
      <EvidenceItem key={e.id} e={e} />
    ))}
    {a.evidence.length > 2 && <a href={graphLink({ edge: a.id })}>See all {a.evidence.length} quotes</a>}
  </div>
);

function Passages({ chunks }: { chunks: ScoredChunk[] }) {
  const open = useOpenPassage();
  return (
    <section className="block">
      <h3>Supporting passages</h3>
      <ul className="passages">
        {chunks.map(({ chunk, document_title, sources }) => (
          <li key={chunk.id}>
            <button type="button" className="link" onClick={() => open({ chunkId: chunk.id })}>
              {document_title}
            </button>
            {place(chunk) && <span className="muted">, {place(chunk)}</span>}
            <p className="excerpt">{chunk.text}</p>
            <p className="facts">
              {Object.entries(sources)
                .sort((a, b) => a[1] - b[1])
                .map(([leg, rank]) => (
                  <span key={leg}>
                    Number {rank} in {legLabel(leg)}
                  </span>
                ))}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

export const EntityLink = ({ id, name, type }: { id: string; name: string; type: string }) => (
  <a href={graphLink({ entity: id })} className="entity-link">
    <TypeMark type={type} /> {name}
  </a>
);
