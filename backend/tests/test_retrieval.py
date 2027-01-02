"""Retrieval on a hand-built corpus. The graph is a stub of the GraphStore/Projection interfaces; cache and database are real."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest
from graphrag.cache.store import SqliteCache
from graphrag.config import Settings
from graphrag.db import Database, bump_index_version, now
from graphrag.embeddings import HashingEmbedder
from graphrag.models import Assertion, Community, Entity, Evidence, Principal
from graphrag.retrieval.engine import HEAD, RetrievalEngine, _Query
from graphrag.retrieval.linking import NameIndex
from graphrag.retrieval.paths import EdgeScorer, _search
from graphrag.retrieval.router import route
from graphrag.retrieval.text import content_terms, fts_query, normalise

# chunk id -> (group, text); one document per chunk
CHUNKS = {
    "c1": ("default", "Orion Labs acquired Pixel Forge in 2021."),
    "c2": ("default", "Jane Smith is the chief executive of Orion Labs."),
    "c3": ("default", "Orion Labs is headquartered in Lisbon."),
    "c4": ("default", "Pixel Forge develops the Lumen engine."),
    "c5": ("default", "Mangoes ripen quickly in warm kitchens."),
    "c6": ("default", "Mangoes ripen quickly in warm kitchens."),
    "c7": ("default", "Mercury ships parcels across the river."),
    "c8": ("default", "Mercury stores telemetry for operators."),
    "s1": ("secret", "Orion Labs quietly acquired Nightfall Systems, maker of the Lumen engine rival."),
    "s2": ("secret", "Jane Smith founded Nightfall Systems with Pixel Forge engineers."),
}
# id -> (type, name, aliases, chunks)
ENTITIES = {
    "orion": ("ORGANIZATION", "Orion Labs", ["OL"], ["c1", "c2", "c3", "s1"]),
    "pixel": ("ORGANIZATION", "Pixel Forge Inc", [], ["c1", "c4", "s2"]),
    "jane": ("PERSON", "Jane Smith", [], ["c2", "s2"]),
    "lisbon": ("LOCATION", "Lisbon", [], ["c3"]),
    "lumen": ("TECHNOLOGY", "Lumen", [], ["c4", "s1"]),
    "merc1": ("ORGANIZATION", "Mercury", [], ["c7"]),
    "merc2": ("PRODUCT", "Mercury", [], ["c8"]),
    "night": ("ORGANIZATION", "Nightfall Systems", [], ["s1", "s2"]),
}
# id -> (subject, relation, object, evidence chunks)
ASSERTIONS = {
    "a1": ("orion", "ACQUIRED", "pixel", ["c1"]),
    "a2": ("orion", "HAS_CEO", "jane", ["c2"]),
    "a3": ("orion", "HEADQUARTERED_IN", "lisbon", ["c3"]),
    "a4": ("pixel", "DEVELOPS", "lumen", ["c4"]),
    "x1": ("orion", "ACQUIRED", "night", ["s1"]),
    "x2": ("jane", "FOUNDED", "night", ["s2"]),
    "x3": ("night", "COMPETES_WITH", "lumen", ["s1"]),
}
DEFAULT = Principal(name="reader", groups=frozenset({"default"}))
BOTH = Principal(name="chief", groups=frozenset({"default", "secret"}))
MODES = ("keyword", "vector", "hybrid", "local", "multi_hop", "global", "auto")


class StubProjection:
    def __init__(self, chunks, mentions, edges):
        self.chunk_ids, self.entity_ids, self._mentions, self._edges = sorted(chunks), sorted(mentions), mentions, edges
        self.last_reset = None

    def neighbors(self, e):
        return [(o, a) for a, s, o in self._edges if s == e] + [(s, a) for a, s, o in self._edges if o == e]

    def entity_chunks(self, e):
        return self._mentions.get(e, [])

    def degree(self, e):
        return len(self.neighbors(e))

    def ppr(self, entity_reset, chunk_reset, damping, include_relations=True):
        self.last_reset = (entity_reset, chunk_reset)
        nodes = self.entity_ids + self.chunk_ids
        at = {n: i for i, n in enumerate(nodes)}
        w = np.zeros((len(nodes), len(nodes)))
        for e, chunks in self._mentions.items():
            for c in chunks:
                w[at[e], at[c]] = w[at[c], at[e]] = 1
        for _, s, o in self._edges:
            w[at[s], at[o]] = w[at[o], at[s]] = 1
        step = w / np.maximum(w.sum(axis=0), 1)
        reset = np.array([{**entity_reset, **chunk_reset}.get(n, 0.0) for n in nodes])
        p = reset.copy()
        for _ in range(60):
            p = (1 - damping) * reset + damping * step @ p
        return {n: p[at[n]] for n in self.entity_ids}, {n: p[at[n]] for n in self.chunk_ids}


class StubGraph:
    def __init__(self, chunks=CHUNKS):
        self.chunks, self.calls, self._projections = chunks, 0, {}

    def _sees(self, groups):
        return {c for c, (g, _) in self.chunks.items() if g in groups}

    def entities(self, groups):
        self.calls += 1
        seen, out = self._sees(groups), {}
        for i, (kind, name, aliases, chunks) in ENTITIES.items():
            n = len(seen & set(chunks))
            if n:
                out[i] = Entity(id=i, type=kind, name=name, aliases=aliases, mention_count=n)
        return out

    def assertions(self, groups, *, entity_ids=None, ids=None, relations=None, with_evidence=True):
        seen, out = self._sees(groups), []
        for i, (s, rel, o, chunks) in ASSERTIONS.items():
            chunks = [c for c in chunks if c in seen]
            if not chunks or (ids is not None and i not in ids) or (entity_ids is not None and not {s, o} & entity_ids):
                continue
            evidence = [
                Evidence(id=f"e-{i}-{c}", assertion_id=i, document_id=f"d-{c}", document_title=c, chunk_id=c,
                         quote=self.chunks[c][1], confidence=0.9, extractor="t") for c in chunks
            ]  # fmt: skip
            out.append(Assertion(id=i, subject_id=s, subject=ENTITIES[s][1], relation=rel, raw_predicate=rel.lower(), object_id=o,
                                 object=ENTITIES[o][1], evidence=evidence if with_evidence else []))  # fmt: skip
        return out

    def projection(self, groups):
        if groups not in self._projections:
            seen = self._sees(groups)
            mentions = {i: [c for c in e[3] if c in seen] for i, e in ENTITIES.items()}
            edges = [(i, s, o) for i, (s, _, o, chunks) in ASSERTIONS.items() if seen & set(chunks)]
            self._projections[groups] = StubProjection(seen, {i: m for i, m in mentions.items() if m}, edges)
        return self._projections[groups]

    def communities(self, groups, level=None):
        def make(i, level, members, ids):
            facts = self.assertions(groups, ids=ids)
            return Community(id=i, level=level, title=i, summary=" ".join(a.evidence[0].quote for a in facts),
                             entity_ids=members, evidence_ids=[e.id for a in facts for e in a.evidence])  # fmt: skip

        if "default" not in groups:
            return []
        return [
            make("parent", 0, ["orion", "jane", "lisbon", "pixel", "lumen"], {"a1", "a2", "a3", "a4", "x1"}),
            make("child", 1, ["orion", "jane", "lisbon"], {"a2", "a3"}),
            make("other", 0, ["merc1", "merc2"], set()),
        ]


def build(tmp_path, chunks=CHUNKS, **kwargs):
    settings = Settings(data_dir=tmp_path, _env_file=None, **kwargs.pop("settings", {}))
    db, cache = Database(settings.db_path), SqliteCache(settings.cache_path)
    embedder = HashingEmbedder(cache)
    with db.write() as con:
        for cid, (group, text) in chunks.items():
            add_chunk(con, embedder, cid, group, text)
        for aid, (_, _, _, where) in ASSERTIONS.items():
            s, rel, o, _ = ASSERTIONS[aid]
            for e in (s, o):
                con.execute("INSERT OR IGNORE INTO entities VALUES(?,?,?,?,'[]')", (e, ENTITIES[e][0], ENTITIES[e][1], e))
            con.execute(
                "INSERT INTO assertions(id,subject_id,relation,raw_predicate,object_id,confidence) VALUES(?,?,?,?,?,1)",
                (aid, s, rel, rel, o),
            )
            for c in where:
                if c in chunks:
                    row = (f"e-{aid}-{c}", aid, c, f"d-{c}", chunks[c][1], 0, len(chunks[c][1]), 0.9, "t")
                    con.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?,?,?)", row)
    return RetrievalEngine(settings, db, StubGraph(chunks), embedder, cache, **kwargs)


def add_chunk(con, embedder, cid, group, text):
    con.execute(
        "INSERT INTO documents(id,filename,title,media_type,sha256,size_bytes,access_group,created_at,updated_at)"
        " VALUES(?,?,?,'text/plain',?,1,?,?,?)",
        (f"d-{cid}", cid, cid, cid, group, now(), now()),
    )
    sha = hashlib.sha256(text.encode()).hexdigest()
    con.execute("INSERT INTO chunks(id,document_id,ordinal,text,sha256) VALUES(?,?,0,?,?)", (cid, f"d-{cid}", text, sha))
    con.execute("INSERT INTO chunks_fts(text,chunk_id) VALUES(?,?)", (text, cid))
    vector = embedder.embed([text])[0].astype("<f4").tobytes()
    con.execute("INSERT INTO chunk_vectors VALUES(?,?,?,?)", (cid, embedder.name, embedder.dim, vector))


@pytest.fixture
def engine(tmp_path):
    return build(tmp_path)


def ids(result):
    return [c.chunk.id for c in result.chunks]


def stages(result):
    return [s.stage for s in result.trace]


def links(text, engine, groups=DEFAULT.groups, limit=5):
    index = NameIndex(engine.graph.entities(groups))
    return index.link(text, engine.embedder, lambda: engine.embedder.embed([text])[0], limit)


# ---------- modes ----------
@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("keyword", ["keyword"]),
        ("vector", ["vector"]),
        ("hybrid", ["keyword", "vector"]),
        ("local", ["entity_linking", "keyword", "vector", "graph_ppr", "bridge"]),
        ("multi_hop", ["entity_linking", "keyword", "vector", "graph_ppr", "bridge", "paths"]),
        ("global", ["entity_linking", "keyword", "vector", "communities"]),
    ],
)
def test_modes_run_their_legs(engine, mode, expected):
    r = engine.retrieve("Who is the chief executive of Orion Labs?", DEFAULT, mode)
    assert r.mode == mode
    assert set(stages(r)) == {*expected, "router", "fusion", "evidence"}
    assert ids(r)[0] == "c2"
    assert all(s.ms >= 0 for s in r.trace)
    assert [c.score for c in r.chunks] == sorted((c.score for c in r.chunks), reverse=True)
    assert (r.top_dense_score is None) == (mode == "keyword")
    assert bool(r.entities) == (mode in ("local", "multi_hop", "global"))
    assert bool(r.assertions) == (mode in ("local", "multi_hop"))
    if r.assertions:
        assert all(a.evidence for a in r.assertions)
        assert r.assertions[0].id == "a2"


def test_rrf_scores_and_sources(engine):
    r = engine.retrieve("chief executive", DEFAULT, "hybrid")
    top = r.chunks[0]
    assert top.sources == {"keyword": 1, "vector": 1}
    assert top.score == pytest.approx(2 / 61)


def test_graph_leg_reaches_a_chunk_without_shared_words(engine):
    found = {m: engine.retrieve("Who runs OL?", DEFAULT, m, top_k=3) for m in ("hybrid", "local")}
    assert not any("graph" in c.sources for c in found["hybrid"].chunks)
    assert any("graph" in c.sources for c in found["local"].chunks)
    assert "c2" in ids(found["local"])


def test_global_skips_overlapping_communities_and_collects_evidence(engine):
    r = engine.retrieve("What are the main themes across all documents?", DEFAULT)
    assert r.mode == "global"
    chosen = [c.id for c in r.communities]
    assert "other" in chosen
    assert len({"parent", "child"} & set(chosen)) == 1
    assert any("community" in c.sources for c in r.chunks)


def test_duplicates_collapse(engine):
    r = engine.retrieve("How do mangoes ripen in kitchens?", DEFAULT, "hybrid")
    assert len({"c5", "c6"} & set(ids(r))) == 1
    assert next(s for s in r.trace if s.stage == "evidence").detail["duplicates"] == 1


def test_coverage_and_dense_score_support_abstention(engine):
    good = engine.retrieve("Where is Orion Labs headquartered?", DEFAULT, "hybrid")
    bad = engine.retrieve("quantum chromodynamics lattice", DEFAULT, "hybrid")
    assert good.term_coverage == 1.0  # the porter stemmer is shared with the index
    assert bad.term_coverage == 0.0
    assert good.top_dense_score > bad.top_dense_score


def test_top_k_and_invalid_mode(engine):
    assert len(engine.retrieve("Orion Labs Lumen Mercury", DEFAULT, "hybrid", top_k=2).chunks) == 2
    with pytest.raises(ValueError, match="mode"):
        engine.retrieve("x", DEFAULT, "magic")


@pytest.mark.parametrize("leg", ["keyword", "vector", "graph", "bridge", "path"])
def test_leg_ablation(tmp_path, leg):
    engine = build(tmp_path, leg_weights={leg: 0})
    r = engine.retrieve("How are Jane Smith and Lumen connected?", DEFAULT, "multi_hop")
    assert r.chunks
    assert all(leg not in c.sources for c in r.chunks)
    with pytest.raises(ValueError, match="unknown legs"):
        build(tmp_path / "b", leg_weights={"typo": 1})


def test_ppr_resets(tmp_path):
    engine = build(tmp_path, settings={"ppr_passage_weight": 0.5})
    head = ids(engine.retrieve("Orion Labs in Lisbon", DEFAULT, "hybrid"))[:HEAD]
    engine.retrieve("Orion Labs in Lisbon", DEFAULT, "local")
    entity, chunk = engine.graph.projection(DEFAULT.groups).last_reset
    assert sum(entity.values()) + sum(chunk.values()) == pytest.approx(1)
    assert entity["lisbon"] == pytest.approx(3 * entity["orion"])  # 1 chunk against 3
    assert set(chunk) == set(head)
    assert sum(chunk.values()) == pytest.approx(0.5 * sum(entity.values()))
    plain = build(tmp_path / "b", settings={"ppr_passage_weight": 0})
    plain.retrieve("Orion Labs in Lisbon", DEFAULT, "local")
    assert plain.graph.projection(DEFAULT.groups).last_reset[1] == {}


def bridge(engine, question, head, linked=(), groups=DEFAULT.groups):
    q = _Query(question, engine.embedder, engine._scope(engine.db.index_version(), groups), groups)
    found = [x for x in links(question, engine, groups) if x.entity.id in linked]
    with engine.db.connect() as con:
        return engine._bridge(con, q, found, head)


def test_bridge_finds_the_missing_words_through_a_shared_entity(engine):
    question = "When was the developer of the Lumen engine acquired?"
    assert bridge(engine, question, ["c4"]) == ["c1"]  # c4 names Pixel Forge, c1 says who acquired it
    assert bridge(engine, "Which Lumen engine?", ["c4"]) == []  # nothing is missing
    assert bridge(engine, "Which Lumen mangoes?", ["c4"]) == []  # c5 has the missing word but no shared entity
    assert bridge(engine, "When was Pixel Forge acquired?", ["c4"], {"pixel"}) == []  # named by the question
    assert set(bridge(engine, question, ["c4"], groups=BOTH.groups)) == {"c1", "s1"}


@pytest.mark.parametrize("mode", ["local", "multi_hop", "global", "auto"])
def test_graph_legs_never_move_the_first_hop_hits(engine, mode):
    for question in ("How is Jane Smith connected to Lumen?", "Who runs the company that acquired Pixel Forge?", "Main themes?"):
        r = engine.retrieve(question, DEFAULT, mode)
        assert ids(r)[:HEAD] == ids(engine.retrieve(question, DEFAULT, "hybrid"))[:HEAD]
        assert [c.score for c in r.chunks] == sorted((c.score for c in r.chunks), reverse=True)


def test_only_paths_between_named_entities_rank_chunks(engine):
    joined = engine.retrieve("How is Jane Smith connected to Lumen?", DEFAULT, "multi_hop")
    outward = engine.retrieve("Who runs the company that acquired Pixel Forge?", DEFAULT, "multi_hop")
    assert joined.paths
    assert outward.paths
    assert any("path" in c.sources for c in joined.chunks)
    assert not any("path" in c.sources for c in outward.chunks)


# ---------- linking ----------
@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("who leads orion labs's team", {("orion", "exact")}),
        ("What did OL buy?", {("orion", "alias")}),
        ("what did ol buy?", set()),  # short names need the same case
        ("Is Pixel Forge profitable?", {("pixel", "alias")}),  # legal suffix
        ("Where is Orin Labs?", {("orion", "fuzzy")}),
        ("lumens and lisbo", {("lumen", "fuzzy"), ("lisbon", "fuzzy")}),
        ("Tell me about cooking", set()),
        ("", set()),
    ],
)
def test_linking(engine, question, expected):
    assert {(x.entity.id, x.method) for x in links(question, engine)} == expected


def test_ambiguous_name_keeps_all_candidates_with_split_weight(engine):
    found = links("What is Mercury?", engine)
    assert {x.entity.id for x in found} == {"merc1", "merc2"}
    assert [x.score for x in found] == [0.5, 0.5]


def test_numbers_are_never_fuzzy_matched(engine):
    index = NameIndex({"m": Entity(id="m", type="PRODUCT", name="Falcon Model 4")})
    assert index.link("Is Falcon Model 5 good?", engine.embedder, None, 5) == []
    assert index.link("Is Falcon Modell 4 good?", engine.embedder, None, 5)[0].method == "fuzzy"


def test_embedding_fallback_only_for_semantic_embedders(engine):
    class Semantic:
        semantic = True

        def embed(self, texts):
            return np.array([[1.0, 0.0] if "Lisbon" in t else [0.0, 1.0] for t in texts], dtype=np.float32)

    index = NameIndex(engine.graph.entities(DEFAULT.groups))
    vector = np.array([1.0, 0.0], dtype=np.float32)
    found = index.link("the Portuguese capital", Semantic(), lambda: vector, 5)
    assert [(x.entity.id, x.method) for x in found] == [("lisbon", "embedding")]
    assert index.link("the Portuguese capital", engine.embedder, lambda: vector, 5) == []


def test_max_seeds(engine):
    assert len(links("Orion Labs, Pixel Forge, Jane Smith, Lisbon, Lumen", engine, limit=3)) == 3


# ---------- router ----------
@pytest.mark.parametrize(
    ("question", "mode"),
    [
        ("Give an overview of the documents", "global"),
        ("Give an overview of Orion Labs", "local"),  # names an entity
        ("How are Jane Smith and Lumen connected?", "multi_hop"),
        ("Who runs the company that acquired Pixel Forge?", "multi_hop"),
        ("Where is Orion Labs headquartered?", "local"),
        ("What is Mercury?", "local"),  # two candidates, one mention
    ],
)
def test_router(engine, question, mode):
    assert route(question, links(question, engine))[0] == mode
    r = engine.retrieve(question, DEFAULT)
    step = next(s for s in r.trace if s.stage == "router")
    assert r.mode == mode == step.detail["mode"]
    assert step.detail["requested"] == "auto"
    assert step.detail["reason"]


# ---------- paths ----------
def test_path_between_two_seeds(engine):
    r = engine.retrieve("How is Jane Smith connected to Lumen?", DEFAULT, "multi_hop")
    path = r.paths[0]
    assert path.entity_ids in (["jane", "orion", "pixel", "lumen"], ["lumen", "pixel", "orion", "jane"])
    assert {a.id for a in path.assertions} == {"a2", "a1", "a4"}
    assert all(a.evidence for a in path.assertions)
    assert {c.chunk.id for c in r.chunks if "path" in c.sources} == {"c1", "c2", "c4"}
    for p in r.paths:
        assert len(set(p.entity_ids)) == len(p.entity_ids) == len(p.assertions) + 1


def test_path_score_formula(engine):
    vector = engine.embedder.embed(["Jane Smith Lumen"])[0]
    graph = engine.graph.projection(DEFAULT.groups)
    scorer = EdgeScorer(engine.graph, DEFAULT.groups, engine.embedder, vector, [])
    (path,) = _search(graph, scorer, "jane", 3, "lumen")
    rel = [scorer.relevance[e] for e in ("a2", "a1", "a4")]
    hubs = 1 / np.log2(2 + 3) * 1 / np.log2(2 + 2)  # orion has degree 3, pixel 2
    assert path.score == pytest.approx(np.prod(rel) ** (1 / 3) * hubs)


def test_max_hops_limits_paths(tmp_path):
    engine = build(tmp_path, settings={"max_hops": 2})
    r = engine.retrieve("How is Jane Smith connected to Lumen?", DEFAULT, "multi_hop")
    assert r.paths  # no connection within two hops, so paths lead outward instead
    assert all(len(p.assertions) == 2 for p in r.paths)


def test_single_seed_goes_outward(engine):
    r = engine.retrieve("Who runs the company that acquired Pixel Forge?", DEFAULT)
    assert ["pixel", "orion", "jane"] in [p.entity_ids for p in r.paths]
    assert "c2" in ids(r)[:3]


# ---------- access control ----------
@pytest.mark.parametrize("mode", MODES)
def test_hidden_documents_change_nothing(tmp_path, mode):
    """A reader gets the same result whether or not the secret documents exist."""
    full = build(tmp_path / "full")
    visible = build(tmp_path / "visible", {k: v for k, v in CHUNKS.items() if v[0] == "default"})
    for question in ("How are Orion Labs and Lumen related to Nightfall Systems?", "Overview of the main themes", "OL"):
        a, b = (e.retrieve(question, DEFAULT, mode).model_dump(exclude={"trace"}) for e in (full, visible))
        assert a == b
        assert "s1" not in json.dumps(a)
        assert "s2" not in json.dumps(a)
        assert "night" not in json.dumps({**a, "question": ""}).lower()
    seen = full.retrieve("Nightfall Systems", BOTH, mode)
    assert {"s1", "s2"} & set(ids(seen))


def test_trace_holds_no_text(engine):
    r = engine.retrieve("How is Jane Smith connected to Lumen?", DEFAULT)
    dump = json.dumps([s.model_dump() for s in r.trace])
    assert not any(word in dump for word in ("Jane", "Smith", "Lumen", "Orion"))


def test_no_groups_sees_nothing(engine):
    for mode in MODES:
        r = engine.retrieve("Orion Labs", Principal(name="n", groups=frozenset()), mode)
        assert not (r.chunks or r.entities or r.paths or r.communities or r.assertions)


# ---------- cache ----------
def test_cache_hit_and_invalidation_by_version(engine):
    question = "Who is the chief executive of Orion Labs?"
    first = engine.retrieve(question, DEFAULT)
    calls = engine.graph.calls
    second = engine.retrieve(f"  {question.replace(' ', '  ')} ", DEFAULT)
    assert engine.graph.calls == calls
    assert [s.cache_hit for s in second.trace] == [True]
    assert second.trace[0].detail["reason"] == "default"
    assert second.model_dump(exclude={"trace"}) == first.model_dump(exclude={"trace"})
    assert not any(s.cache_hit for s in engine.retrieve(question, DEFAULT, use_cache=False).trace)

    with engine.db.write() as con:
        add_chunk(con, engine.embedder, "c9", "default", "The chief executive of Orion Labs is the chief executive.")
        bump_index_version(con)
    third = engine.retrieve(question, DEFAULT)
    assert not any(s.cache_hit for s in third.trace)
    assert "c9" in ids(third)


def test_cache_is_separate_per_scope_mode_and_settings(engine):
    question = "Nightfall Systems"
    engine.retrieve(question, BOTH)
    assert not any(s.cache_hit for s in engine.retrieve(question, DEFAULT).trace)
    assert not any(s.cache_hit for s in engine.retrieve(question, BOTH, "hybrid").trace)
    assert not any(s.cache_hit for s in engine.retrieve(question.lower(), BOTH).trace)
    joined = Principal(name="odd", groups=frozenset({"default|secret"}))  # same scope_key as BOTH
    assert joined.scope_key == BOTH.scope_key
    assert engine.retrieve(question, joined).chunks == []
    tuned = engine.settings.model_copy(update={"ppr_damping": 0.85})
    other = RetrievalEngine(tuned, engine.db, engine.graph, engine.embedder, engine.cache)
    assert not any(s.cache_hit for s in other.retrieve(question, BOTH).trace)


def test_deleting_a_document_drops_cached_results(engine):
    engine.retrieve("Where is Orion Labs headquartered?", DEFAULT)
    assert engine.cache.invalidate("doc:d-c3") == 1


def test_result_is_not_cached_when_the_index_changes_during_the_run(engine):
    original = engine.graph.entities

    def entities(groups):
        with engine.db.write() as con:
            bump_index_version(con)
        return original(groups)

    engine.graph.entities = entities
    engine.retrieve("Orion Labs", DEFAULT, "local")
    assert engine.cache.entries("retrieval") == []


# ---------- query text ----------
@pytest.mark.parametrize(
    "question",
    [
        '"', "'", "*", "Orion*", "NEAR(Orion Labs, 2)", "text:Orion", 'Orion" OR "1', "-Orion ^Labs", "AND OR NOT", "(((", "{a b}:c",
        "chunk_id : s1", "Orion\x00Labs", "___", "\ud800 Orion", "'; DROP TABLE chunks; --", "C++ C#", "", "   ", "?" * 2000, "Ω≈ç√ 你好",
    ],
)  # fmt: skip
def test_hostile_query_text_is_plain_words(engine, question):
    for mode in ("keyword", "auto"):
        r = engine.retrieve(question, DEFAULT, mode)
        assert not {"s1", "s2"} & set(ids(r))
    with engine.db.connect() as con:
        assert con.execute("SELECT count(*) FROM chunks").fetchone()[0] == len(CHUNKS)


def test_terms():
    assert content_terms("Who is the CEO of Acme's C++ team?") == ["ceo", "acme", "c", "team"]
    assert fts_query(["near", "or"]) == '"near" OR "or"'
    assert normalise(" a\u00a0 b\n") == "a b"


# ---------- questions for a list ----------
def add_list_document(engine, name, group, kinds):
    """One document whose passages are given as (kind, text)."""
    with engine.db.write() as con:
        add_chunk(con, engine.embedder, f"{name}-0", group, kinds[0][1])
        owner = con.execute("SELECT document_id FROM chunks WHERE id=?", (f"{name}-0",)).fetchone()[0]
        con.execute("UPDATE chunks SET kind=? WHERE id=?", (kinds[0][0], f"{name}-0"))
        for n, (kind, text) in enumerate(kinds[1:], 1):
            con.execute(
                "INSERT INTO chunks(id, document_id, ordinal, text, sha256, kind) VALUES(?,?,?,?,?,?)",
                (f"{name}-{n}", owner, n, text, hashlib.sha256(text.encode()).hexdigest(), kind),
            )
        bump_index_version(con)


def test_a_question_for_a_list_brings_the_rest_of_the_table(engine):
    rows = [("table", f"Columns: Parcel boat; Port\nParcel boat: Boat {n}; Port: Lisbon") for n in range(4)]
    add_list_document(engine, "boats", "default", rows)
    add_list_document(engine, "hidden", "secret", [("table", "Columns: Parcel boat; Port\nParcel boat: Ghost; Port: Lisbon")])
    listed = engine.retrieve("Which parcel boats are in Lisbon?", DEFAULT, top_k=2)
    assert {f"boats-{n}" for n in range(4)} <= set(ids(listed)) and "hidden-0" not in ids(listed)
    single = engine.retrieve("Where is the parcel boat Boat 1?", DEFAULT, top_k=2)
    assert len(ids(single)) == 2 and ids(listed)[:2] == ids(
        engine.retrieve("Which parcel boats are in Lisbon?", DEFAULT, "local", top_k=2)
    )
    assert "lists" in stages(listed) and "lists" not in stages(single)
