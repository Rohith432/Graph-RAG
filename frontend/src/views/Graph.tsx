import { type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { api, type Community, type GraphEdge, type GraphNode, type GraphView, type Meta } from "../api";
import { type CanvasHandle, GraphCanvas } from "../GraphCanvas";
import { messageOf, useDebounced, useLoad } from "../hooks";
import { graphLink } from "../route";
import { count, humanize, linkedOnly, percent, place, relationLabel, sentence } from "../text";
import type { Theme } from "../theme";
import { GROUP_COLOURS } from "../types";
import { AssertionFacts, EvidenceItem, Loading, Problem, Statement, StatusTag, TypeMark, useOpenPassage } from "../ui";
import { EntityLink } from "./Turn";

const LIMIT = 300;

const merge = (a: GraphView, b: GraphView): GraphView => ({
  nodes: [...new Map([...a.nodes, ...b.nodes].map((n) => [n.id, n])).values()],
  edges: [...new Map([...a.edges, ...b.edges].map((e) => [e.id, e])).values()],
  truncated: a.truncated || b.truncated,
});

export function Graph({ meta, params, theme }: { meta: Meta; params: URLSearchParams; theme: Theme }) {
  const entity = params.get("entity");
  const edge = params.get("edge");
  const community = params.get("community") ?? "";
  const selected = entity ?? edge;
  const go = (next: { entity?: string; edge?: string; community?: string }) => {
    const p = { community, ...next };
    location.hash = graphLink(Object.fromEntries(Object.entries(p).filter(([, v]) => v)));
  };

  const relationNames = useMemo(() => meta.relations.map((r) => r.name), [meta]);
  const [types, setTypes] = useState(() => new Set(meta.entity_types));
  const [relations, setRelations] = useState(() => new Set(relationNames));
  const [byGroup, setByGroup] = useState(false);
  const [asList, setAsList] = useState(false);
  const [showUnlinked, setShowUnlinked] = useState(false);
  const [extra, setExtra] = useState<GraphView | null>(null);
  const [expandError, setExpandError] = useState<string | null>(null);
  const canvas = useRef<CanvasHandle>(null);
  const details = useRef<HTMLElement>(null);

  const typeQuery = types.size === meta.entity_types.length ? "" : [...types].join(",");
  const relationQuery = relations.size === relationNames.length ? "" : [...relations].join(",");
  const nothing = types.size === 0;
  const query = { types: typeQuery, relations: relationQuery, community, limit: LIMIT };
  const queryKey = JSON.stringify(query);
  const base = useLoad(nothing ? null : queryKey, (s) => api.graph(query, s));
  const communities = useLoad("communities", api.communities);

  useEffect(() => setExtra(null), [queryKey]);

  const expand = async (id: string) => {
    setExpandError(null);
    try {
      const more = await api.neighborhood(id);
      setExtra((x) => (x ? merge(x, more) : more));
    } catch (e) {
      setExpandError(messageOf(e));
    }
  };

  const all = useMemo<GraphView>(() => {
    const shown = base.data ?? { nodes: [], edges: [], truncated: false };
    const both = extra ? merge(shown, extra) : shown;
    const nodes = both.nodes.filter((n) => types.has(n.type) || !meta.entity_types.includes(n.type));
    const ids = new Set(nodes.map((n) => n.id));
    // With no relationship type ticked the server would return all of them, so the filter is applied here too.
    return { nodes, edges: both.edges.filter((e) => ids.has(e.source) && ids.has(e.target) && relations.has(e.relation)), truncated: shown.truncated };
  }, [base.data, extra, types, relations, meta]);
  const linked = useMemo(() => linkedOnly(all.nodes, all.edges, entity), [all, entity]);
  const view = useMemo<GraphView>(() => (showUnlinked ? all : { ...all, nodes: linked }), [all, linked, showUnlinked]);
  const unlinked = all.nodes.length - linked.length;

  // A linked entity may lie outside the first view.
  const absent = entity !== null && base.data !== null && !base.loading && !all.nodes.some((n) => n.id === entity);
  useEffect(() => {
    if (absent) void expand(entity!);
  }, [absent, entity]);

  useEffect(() => {
    if (selected && matchMedia("(max-width: 900px)").matches) details.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  const { groups, legend } = useMemo(() => {
    const size = new Map<string, number>();
    for (const n of view.nodes) if (n.community_id) size.set(n.community_id, (size.get(n.community_id) ?? 0) + 1);
    const top = [...size.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, GROUP_COLOURS.light.length);
    const title = new Map(communities.data?.communities.map((c) => [c.id, c.title]));
    return { groups: new Map(top.map(([id], i) => [id, i + 1])), legend: top.map(([id, n], i) => ({ id, n, number: i + 1, title: title.get(id) ?? "Untitled group" })) };
  }, [view.nodes, communities.data]);

  const filters = (
    <>
      <fieldset>
        <legend>Entity types</legend>
        <CheckAll all={meta.entity_types} chosen={types} set={setTypes} />
        {meta.entity_types.map((t) => (
          <Check key={t} value={t} chosen={types} set={setTypes}>
            <TypeMark type={t} label />
          </Check>
        ))}
      </fieldset>
      <fieldset>
        <legend>Relationship types</legend>
        <CheckAll all={relationNames} chosen={relations} set={setRelations} />
        <div className="scroll-list">
          {meta.relations.map((r) => (
            <Check key={r.name} value={r.name} chosen={relations} set={setRelations} title={r.description}>
              {sentence(relationLabel(r.name))}
            </Check>
          ))}
        </div>
      </fieldset>
    </>
  );

  return (
    <>
      <h1 className="sr-only">Graph</h1>
      <div className="graph">
        <div className="graph-tools">
          <EntitySearch onPick={(id) => go({ entity: id })} />
          <CommunityFilter communities={communities.data?.communities ?? []} value={community} onChange={(c) => go({ community: c })} />
          <details className="filters" open={matchMedia("(min-width: 901px)").matches}>
            <summary>Filter and key</summary>
            {filters}
            <p className="line-key">
              <svg viewBox="0 0 30 6" aria-hidden="true">
                <path d="M0 3h30" className="dispute-line" />
              </svg>
              Sources disagree
            </p>
            <p className="line-key">
              <svg viewBox="0 0 30 6" aria-hidden="true">
                <path d="M0 3h30" className="replaced-line" />
              </svg>
              Replaced by later information
            </p>
          </details>
        </div>

        <section className="graph-stage" aria-label="Entities and relationships">
          <div className="stage-bar">
            <Choice label="Show as" options={["Map", "List"]} value={asList ? "List" : "Map"} onChange={(v) => setAsList(v === "List")} />
            {!asList && <Choice label="Colour by" options={["Type", "Community"]} value={byGroup ? "Community" : "Type"} onChange={(v) => setByGroup(v === "Community")} />}
            {!asList && (
              <div className="zoom">
                <button type="button" aria-label="Zoom in" onClick={() => canvas.current?.zoom(1.3)}>
                  +
                </button>
                <button type="button" aria-label="Zoom out" onClick={() => canvas.current?.zoom(1 / 1.3)}>
                  −
                </button>
                <button type="button" onClick={() => canvas.current?.fit()}>
                  Fit
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setExtra(null);
                    canvas.current?.reset();
                    location.hash = "#/graph";
                  }}
                >
                  Reset
                </button>
              </div>
            )}
          </div>
          <p className="muted stage-note" role="status">
            {base.loading ? "Loading the graph…" : `${count(view.nodes.length, "entity", "entities")}, ${count(view.edges.length, "relationship")}.`}
            {view.truncated && ` Only the first ${LIMIT} entities were loaded. Filter, or search for an entity, to see others.`}
          </p>
          {(unlinked > 0 || showUnlinked) && (
            <label className="check stage-check">
              <input type="checkbox" checked={showUnlinked} onChange={(e) => setShowUnlinked(e.target.checked)} />
              Also show {count(unlinked, "entity", "entities")} without a relationship here
            </label>
          )}
          {base.error && <Problem message={base.error} retry={base.reload} />}
          {expandError && <Problem message={expandError} />}
          {!base.loading && !base.error && view.nodes.length === 0 && (
            <p className="empty">
              {meta.counts.entities === 0 ? (
                <>
                  No entities yet. <a href="#/documents">Add documents</a> to build the graph.
                </>
              ) : (
                unlinked > 0 ? "No relationships match. Tick the box above to see the entities." : "No entities match these filters. Tick more types to see them."
              )}
            </p>
          )}
          {asList ? (
            <GraphList view={view} />
          ) : (
            <GraphCanvas ref={canvas} nodes={view.nodes} edges={view.edges} selected={selected} groups={byGroup ? groups : null} theme={theme} onSelect={(s) => go(s ?? {})} />
          )}
          {byGroup && !asList && (
            <ol className="group-key">
              {legend.map((g) => (
                <li key={g.id}>
                  <span className={`swatch group-${g.number}`} aria-hidden="true" />
                  <button type="button" className="link" onClick={() => go({ community: g.id })}>
                    {g.number}. {g.title}
                  </button>
                </li>
              ))}
            </ol>
          )}
        </section>

        <aside ref={details} className="graph-details" aria-label="Details">
          {entity ? <EntityDetails key={entity} id={entity} onExpand={() => void expand(entity)} /> : edge ? <EdgeDetails key={edge} id={edge} /> : <p className="muted">Choose an entity or a relationship to see where it comes from.</p>}
        </aside>
      </div>
    </>
  );
}

function Check({ value, chosen, set, title, children }: { value: string; chosen: Set<string>; set: (s: Set<string>) => void; title?: string; children: ReactNode }) {
  return (
    <label className="check" title={title}>
      <input
        type="checkbox"
        checked={chosen.has(value)}
        onChange={(e) => {
          const next = new Set(chosen);
          if (e.target.checked) next.add(value);
          else next.delete(value);
          set(next);
        }}
      />
      {children}
    </label>
  );
}

function CheckAll({ all, chosen, set }: { all: string[]; chosen: Set<string>; set: (s: Set<string>) => void }) {
  const full = chosen.size === all.length;
  return (
    <button type="button" className="link" onClick={() => set(new Set(full ? [] : all))}>
      {full ? "Untick all" : "Tick all"}
    </button>
  );
}

function Choice({ label, options, value, onChange }: { label: string; options: string[]; value: string; onChange: (v: string) => void }) {
  const name = useId();
  return (
    <fieldset className="choice">
      <legend>{label}</legend>
      {options.map((o) => (
        <label key={o}>
          <input type="radio" name={name} checked={o === value} onChange={() => onChange(o)} />
          <span>{o}</span>
        </label>
      ))}
    </fieldset>
  );
}

function EntitySearch({ onPick }: { onPick: (id: string) => void }) {
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const found = useLoad(term || null, (s) => api.entities(term, s));
  return (
    <div className="entity-search">
      <label htmlFor="entity-q">Find an entity</label>
      <input id="entity-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off" />
      <div aria-live="polite">
        {found.error && <Problem message={found.error} />}
        {term && found.data?.entities.length === 0 && !found.loading && <p className="muted">No entity matches “{term}”.</p>}
        {term && found.data && found.data.entities.length > 0 && (
          <ul className="found">
            {found.data.entities.map((e) => (
              <li key={e.id}>
                <button
                  type="button"
                  className="link"
                  onClick={() => {
                    onPick(e.id);
                    setQ("");
                  }}
                >
                  <TypeMark type={e.type} /> {e.name}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function CommunityFilter({ communities, value, onChange }: { communities: Community[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="field">
      <label htmlFor="community">Community</label>
      <select id="community" value={value} onChange={(e) => onChange(e.target.value)} aria-describedby="community-help">
        <option value="">All</option>
        {communities.map((c) => (
          <option key={c.id} value={c.id}>
            {c.title} ({c.size})
          </option>
        ))}
      </select>
      <p id="community-help" className="muted">
        A group of closely linked entities.
      </p>
    </div>
  );
}

function GraphList({ view }: { view: GraphView }) {
  const name = new Map(view.nodes.map((n) => [n.id, n.name]));
  const nodes = [...view.nodes].sort((a, b) => b.degree - a.degree || a.name.localeCompare(b.name));
  return (
    <div className="graph-list">
      <h2>Entities</h2>
      <ul>
        {nodes.map((n: GraphNode) => (
          <li key={n.id}>
            <EntityLink id={n.id} name={n.name} type={n.type} /> <span className="muted">{count(n.degree, "relationship")}</span>
          </li>
        ))}
      </ul>
      <h2>Relationships</h2>
      <ul>
        {view.edges.map((e: GraphEdge) => (
          <li key={e.id}>
            <a href={graphLink({ edge: e.id })}>
              {name.get(e.source)} <span className="rel">{relationLabel(e.relation)}</span> {name.get(e.target)}
            </a>
            <StatusTag status={e.status} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function EntityDetails({ id, onExpand }: { id: string; onExpand: () => void }) {
  const { data, error, reload } = useLoad(id, (s) => api.entity(id, s));
  const open = useOpenPassage();
  if (error) return <Problem message={error} retry={reload} />;
  if (!data) return <Loading what="the entity" />;
  const { entity: e, assertions, mentions, possible_same_as } = data;
  return (
    <>
      <h2>{e.name}</h2>
      <p className="facts">
        <TypeMark type={e.type} label />
        <span>
          Mentioned {count(e.mention_count, "time")} in {count(e.document_count, "document")}
        </span>
      </p>
      {e.aliases.length > 0 && <p>Also called {e.aliases.join(", ")}</p>}
      <button type="button" onClick={onExpand}>
        Show its neighbours on the map
      </button>
      <h3>Relationships</h3>
      {assertions.length === 0 && <p className="muted">No document states a relationship for this entity.</p>}
      <ul className="assertions">
        {assertions.map((a) => (
          <li key={a.id}>
            <details>
              <summary>
                <Statement a={a} />
                <AssertionFacts a={a} />
              </summary>
              {a.evidence.map((x) => (
                <EvidenceItem key={x.id} e={x} />
              ))}
            </details>
          </li>
        ))}
      </ul>
      {possible_same_as.length > 0 && (
        <>
          <h3>Possible duplicates</h3>
          <p className="muted">Kept separate because the documents do not settle it.</p>
          <ul>
            {possible_same_as.map((p) => (
              <li key={p.entity.id}>
                <EntityLink id={p.entity.id} name={p.entity.name} type={p.entity.type} />{" "}
                <span className="muted">
                  {percent(p.score)} similar. {sentence(humanize(p.reason))}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <h3>Mentions</h3>
      <ul className="mentions">
        {mentions.map((m, i) => (
          <li key={i}>
            <p className="source-text">{m.context}</p>
            <button type="button" className="link" onClick={() => open({ chunkId: m.chunk_id, quote: m.surface })}>
              {m.document_title}
            </button>
            {m.page !== null && `, ${place({ page: m.page, section: null })}`}
          </li>
        ))}
      </ul>
    </>
  );
}

function EdgeDetails({ id }: { id: string }) {
  const { data: a, error, reload } = useLoad(id, (s) => api.assertion(id, s));
  if (error) return <Problem message={error} retry={reload} />;
  if (!a) return <Loading what="the relationship" />;
  return (
    <>
      <h2 className="statement">
        <Statement a={a} />
      </h2>
      <AssertionFacts a={a} />
      <p className="muted">Wording in the text: “{a.raw_predicate}”</p>
      <h3>Evidence</h3>
      {a.evidence.map((e) => (
        <EvidenceItem key={e.id} e={e} />
      ))}
      <p>
        <a href={graphLink({ entity: a.subject_id })}>{a.subject}</a>
        {a.object_id && (
          <>
            {" and "}
            <a href={graphLink({ entity: a.object_id })}>{a.object}</a>
          </>
        )}
      </p>
    </>
  );
}
