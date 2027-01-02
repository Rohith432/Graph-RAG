import { useId } from "react";
import type { Answer, Assertion, Conflict, GraphPath, ScoredChunk, UserFact } from "../api";
import { replyKind, searchedFor, type TurnView, wasSearched, withheldReason, writtenByModel } from "../conversation";
import { modeLabel } from "../modes";
import { graphLink } from "../route";
import { count, duration, hopForward, legLabel, place, predicate, segmentAnswer, sentence, splitCitations } from "../text";
import { AssertionFacts, EvidenceItem, Quote, Statement, TypeMark, useOpenPassage } from "../ui";

export function TurnItem({ t, facts, onOption }: { t: TurnView; facts: UserFact[]; onOption: (text: string) => void }) {
  const heading = useId();
  const searched = searchedFor(t);
  const answer = t.answer;
  return (
    <article className="turn" aria-labelledby={heading}>
      <h2 id={heading} className="asked">
        {t.question}
      </h2>
      {!t.kept && <p className="muted">Single question, not part of the conversation</p>}
      {searched && <p className="muted">Searched for: {searched}</p>}
      <Reply t={t} onOption={onOption} />
      {!!t.rewrite?.used_facts.length && <ToldFacts ids={t.rewrite.used_facts} facts={facts} />}
      {answer && answer.conflicts.length > 0 && <Conflicts conflicts={answer.conflicts} />}
      {t.response && t.response.retrieval.paths.length > 0 && <Paths paths={t.response.retrieval.paths} />}
      <Details t={t} />
    </article>
  );
}

function Reply({ t, onOption }: { t: TurnView; onOption: (text: string) => void }) {
  const answer = t.answer;
  const kind = replyKind(t);
  if (kind === "withheld" || !answer)
    return (
      <div className="withheld">
        <p>{withheldReason(t.withheld)}</p>
        <p className="muted">Ask again to search the documents you can open now.</p>
      </div>
    );
  if (kind === "clarify") {
    const options = t.rewrite!.options ?? [];
    return (
      <div className="app-reply">
        <p>{t.rewrite!.clarify}</p>
        {options.length > 0 && (
          <ul className="options" aria-label="Possible answers">
            {options.map((o) => (
              <li key={o}>
                <button type="button" onClick={() => onOption(o)}>
                  {o}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }
  if (kind === "told")
    return (
      <div className="told">
        <p className="app-reply">{answer.text}</p>
        <p className="muted">From what you told me, not from your documents.</p>
      </div>
    );
  if (kind === "app") return <p className="app-reply">{answer.text}</p>;
  return (
    <div className="reading">
      <div className="reading-main">
        {kind === "abstained" ? <Abstained answer={answer} near={t.response?.retrieval.chunks.length ?? 0} /> : <AnswerText answer={answer} />}
        {answer.dropped_claims > 0 && <p className="muted">{count(answer.dropped_claims, "statement was", "statements were")} left out because the quoted source could not be confirmed.</p>}
        {writtenByModel(answer) && <p className="byline">AI-generated, check the sources. Written by {answer.generator}.</p>}
        {kind === "answer" && !writtenByModel(answer) && <p className="byline">Written offline from sentences in the documents.</p>}
      </div>
      {answer.citations.length > 0 && <Sources answer={answer} />}
    </div>
  );
}

function ToldFacts({ ids, facts }: { ids: string[]; facts: UserFact[] }) {
  const known = facts.filter((f) => ids.includes(f.id));
  return (
    <div className="told">
      <h3>You told me</h3>
      {known.length > 0 ? (
        <ul>
          {known.map((f) => (
            <li key={f.id}>{f.text}</li>
          ))}
        </ul>
      ) : (
        <p>Something you have since deleted.</p>
      )}
      <p className="muted">Used to understand the question. It is not evidence from a document.</p>
    </div>
  );
}

function Details({ t }: { t: TurnView }) {
  const r = t.response;
  const href = `#/inspect/pipeline?${new URLSearchParams({ turn: t.id })}`;
  if (t.withheld || !wasSearched(t)) 
    return (
      <p className="byline">
        <a href={href}>See how this was understood</a>
      </p>
    );
  const steps = <a href={href}>See each step</a>;
  const passages = r?.retrieval.chunks ?? [];
  return (
    <details className="fold">
      <summary>{passages.length ? `Search details and ${count(passages.length, "supporting passage")}` : "Search details"}</summary>
      {r ? (
        <p className="byline">
          {sentence(modeLabel(r.retrieval.mode))} search, answered in {duration(r.total_ms)}
          {r.answer_cache_hit && ", reusing a saved answer"}. {steps}
        </p>
      ) : (
        <p className="byline">Passages and timings are only kept until the page is reloaded. Ask again to see them. {steps}</p>
      )}
      {passages.length > 0 && <Passages chunks={passages} />}
    </details>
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
      <p className="muted">{near ? "The closest passages are in the search details below. " : ""}Try naming the person, organization or document you mean, or add a document that covers it.</p>
    </div>
  );
}

function Sources({ answer }: { answer: Answer }) {
  const open = useOpenPassage();
  return (
    <div className="sources">
      <h3>Sources</h3>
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
    </div>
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
      <Path p={paths[0]!} />
    </div>
    {paths.length > 1 && (
      <details className="fold">
        <summary>{count(paths.length - 1, "more path")}</summary>
        <div className="paths">
          {paths.slice(1).map((p, i) => (
            <Path key={i} p={p} />
          ))}
        </div>
      </details>
    )}
  </section>
);

const Path = ({ p }: { p: GraphPath }) => (
  <ol className="path" aria-label={p.entities.join(", then ")}>
    {p.entities.map((name, j) => (
      <li key={j}>
        <a className="stop" href={graphLink({ entity: p.entity_ids[j]! })}>
          {name}
        </a>
        {p.assertions[j] && <Hop a={p.assertions[j]} forward={hopForward(p, j)} />}
      </li>
    ))}
  </ol>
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
    <section>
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
