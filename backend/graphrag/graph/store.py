"""Property graph in SQLite, derived from raw_extractions. Implements interfaces.GraphStore.

The graph is derived once per access group, from that group's documents only, and the groups are then laid on top of each
other. An id is a hash of content, so the same entity or assertion found in two groups is one row with the mentions or evidence
of both. A mention stays with the entity its own group gave it: when one name resolves differently in two groups, a reader of
both sees both entities. Nothing merges across groups except by equal type and equal normalised canonical name.

Reads work on a snapshot of what one set of access groups can see. Names, counts, periods, qualifiers, confidence, status,
conflicts and communities are computed from visible evidence only, so a hidden document changes nothing a reader gets.
"""

from __future__ import annotations

import gc
import json
import sqlite3
import threading
import time
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..db import Database, bump_index_version
from ..interfaces import LLM, Cache, Embedder
from ..models import Assertion, Community, Conflict, Entity, Evidence
from ..ontology import ENTITY_TYPES, RELATIONS
from . import communities as com
from .facts import (
    REASONS,
    Fact,
    FactConflict,
    Statement,
    clean_interval,
    combine_confidence,
    has_periods,
    judge,
    split_by_validity,
)
from .projection import Projection
from .resolution import ResolvedEntity, Strategy, canonical_surface, normalise, resolve, stable_id, type_group

RULES_VERSION = "3"  # raise it when the same raw extractions give a different graph: existing databases are then derived again
MAX_SCOPES = 8
SAME_AS_COSINE = 0.80  # starting value from research R3, not tuned
MAX_SIMILAR = 5
CONTEXT_CHARS = 80

# table -> (columns, number of leading key columns). Parents come before children.
_TABLES: dict[str, tuple[tuple[str, ...], int]] = {
    "entities": (("id", "type", "name", "norm_name", "aliases_json"), 1),
    "mentions": (("id", "entity_id", "chunk_id", "document_id", "surface", "start", "end", "confidence", "extractor"), 1),
    "assertions": (
        ("id", "subject_id", "relation", "raw_predicate", "object_id", "object_literal", "polarity", "role", "valid_from",
         "valid_to", "status", "confidence"), 1,
    ),
    "evidence": (
        ("id", "assertion_id", "chunk_id", "document_id", "quote", "start", "end", "confidence", "extractor", "origin"), 1,
    ),
    "possible_same_as": (("access_group", "a_id", "b_id", "score", "reason"), 3),
    "merge_log": (("access_group", "entity_id", "surface", "method", "score", "reason"), 6),
}  # fmt: skip
# Unlike the other rows, these belong to one group each. Databases from before that are upgraded.
_GROUP_TABLES = {
    "possible_same_as": "access_group TEXT NOT NULL, a_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE, "
    "b_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE, score REAL NOT NULL, reason TEXT NOT NULL, "
    "PRIMARY KEY(access_group, a_id, b_id)",
    "merge_log": "access_group TEXT NOT NULL, entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE, "
    "surface TEXT NOT NULL, method TEXT NOT NULL, score REAL NOT NULL, reason TEXT NOT NULL",
}
_Rows = dict[str, dict[tuple, tuple]]


# ---------- writing ----------
def _statement(sha256: str, r: dict[str, Any]) -> Statement:
    start, end = clean_interval(r.get("valid_from"), r.get("valid_to"))
    return Statement(sha256, r["confidence"], r["raw_predicate"], r.get("role") or None, start, end)


def _evidence_id(assertion_id: str, chunk_id: str, r: dict[str, Any], s: Statement) -> str:
    """Includes the qualifiers, so a read can find the raw statement behind an evidence row."""
    return stable_id("evi", assertion_id, chunk_id, r["start"], r["end"], s.raw_predicate, s.role, s.valid_from, s.valid_to)


@dataclass
class _Raw:
    """What the documents of one access group say."""

    occurrences: list[tuple[str, str, str]] = field(default_factory=list)
    aliases: list[tuple[str, str, str]] = field(default_factory=list)
    first_seen: dict[tuple[str, str, str], tuple[int, int]] = field(default_factory=dict)
    mentions: dict[tuple, dict[str, Any]] = field(default_factory=dict)  # (chunk, start, end, type group) -> best raw mention
    relations: list[tuple] = field(default_factory=list)


def _derive(con: sqlite3.Connection, strategy: Strategy) -> tuple[_Rows, dict[str, int]]:
    """Every derived row, computed from raw_extractions alone."""
    dropped = Counter(mentions=0, relations=0)
    groups: dict[str, _Raw] = defaultdict(_Raw)
    for group, chunk, ordinal, doc, sha, text, entities_json, relations_json in con.execute(
        "SELECT d.access_group, c.id, c.ordinal, c.document_id, d.sha256, c.text, r.entities_json, r.relations_json "
        "FROM raw_extractions r JOIN chunks c ON c.id=r.chunk_id JOIN documents d ON d.id=c.document_id ORDER BY c.id"
    ):
        raw = groups[group]
        extraction = json.loads(entities_json)
        for e in extraction.get("entities", ()):
            if e["type"] not in ENTITY_TYPES or not e["name"].strip() or text[e["start"] : e["end"]] != e["name"]:
                dropped["mentions"] += 1
                continue
            occurrence, at = (doc, e["name"], e["type"]), (ordinal, e["start"])
            raw.occurrences.append(occurrence)
            raw.first_seen[occurrence] = min(raw.first_seen.get(occurrence, at), at)
            m = {**e, "doc": doc, "extractor": extraction["extractor"]}
            key = (chunk, e["start"], e["end"], type_group(e["type"]))
            if key not in raw.mentions or _preference(m) < _preference(raw.mentions[key]):
                raw.mentions[key] = m
        raw.aliases += [(doc, a["name"], a["alias"]) for a in extraction.get("aliases", ()) if a["quote"] in text]
        extraction = json.loads(relations_json)
        for r in extraction.get("relations", ()):
            if r["relation"] in RELATIONS and r["quote"] and text[r["start"] : r["end"]] == r["quote"]:
                raw.relations.append((chunk, doc, sha, extraction["extractor"], r))
            else:
                dropped["relations"] += 1

    rows: _Rows = {t: {} for t in _TABLES}
    entities: dict[str, list[ResolvedEntity]] = defaultdict(list)
    facts: dict[str, tuple[Fact, list[Statement]]] = {}
    for group, raw in sorted(groups.items()):
        resolution = resolve(raw.occurrences, raw.aliases, strategy, raw.first_seen)
        for e in resolution.entities.values():
            entities[e.id].append(e)
        in_chunk: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))  # chunk -> surface -> entities
        in_document: dict[str, set[tuple[str, str]]] = defaultdict(set)  # (entity, type as read there)
        for (chunk, start, end, kind), m in raw.mentions.items():
            eid = resolution.entity_id(m["doc"], m["name"], m["type"])
            mid = stable_id("men", chunk, start, end, kind)
            in_chunk[chunk][m["name"]].add(eid)
            in_document[m["doc"]].add((eid, m["type"]))
            rows["mentions"][(mid,)] = (mid, eid, chunk, m["doc"], m["name"], start, end, float(m["confidence"]), m["extractor"])
        for x in resolution.links:
            rows["possible_same_as"][group, x.a_id, x.b_id] = (group, x.a_id, x.b_id, x.score, x.reason)
        for x in resolution.merges:
            row = (group, x.entity_id, x.surface, x.method, x.score, x.reason)
            rows["merge_log"][row] = row
        dropped["relations"] += _derive_facts(rows["evidence"], facts, raw.relations, in_chunk, in_document, resolution.entity_id)

    for eid, found in entities.items():
        name = canonical_surface(Counter(e.name for e in found), found[0].type)
        aliases = sorted({s for e in found for s in (e.name, *e.aliases)} - {name})
        rows["entities"][(eid,)] = (eid, found[0].type, name, found[0].norm_name, json.dumps(aliases, ensure_ascii=False))
    for fact, statements in facts.values():
        fact.describe(statements)
    judge([facts[i][0] for i in sorted(facts)], lambda e: rows["entities"][(e,)][1] == "LOCATION")
    for f, _ in facts.values():
        rows["assertions"][(f.id,)] = (
            f.id, f.subject_id, f.relation, f.raw_predicate, f.object_id, f.literal, f.polarity, f.role, f.valid_from,
            f.valid_to, f.status, f.confidence,
        )  # fmt: skip
    return rows, dict(dropped)


def _preference(m: dict[str, Any]) -> tuple:
    return (-m["confidence"], m["extractor"], m["type"])


def _origin(r: dict[str, Any]) -> str:
    return "title" if r.get("title_endpoint") else "text"


def _rank(item: tuple) -> tuple:
    """Of equal statements the most confident is kept, and one that names both ends itself before one that needs the title."""
    s, _, _, extractor, r = item
    return (-s.confidence, extractor, _origin(r))


def _derive_facts(
    evidence: dict[tuple, tuple],
    facts: dict[str, tuple[Fact, list[Statement]]],
    relations: list,
    in_chunk: dict,
    in_document: dict[str, set[tuple[str, str]]],
    entity_id: Callable[[str, str, str], str | None],
) -> int:
    """Add what one access group states to `evidence` and `facts`. Returns how many relations could not be used."""
    dropped = 0

    def endpoint(chunk: str, doc: str, name: str, type_: str | None, from_title: bool) -> str | None:
        """An entity actually mentioned in this chunk under this name. A name from the title counts only if the document
        itself mentions that entity somewhere, with that type: a title alone never brings an entity into the graph."""
        if from_title:
            eid = entity_id(doc, name, type_) if type_ else None
            return eid if (eid, type_) in in_document[doc] else None
        here = in_chunk[chunk].get(name, set())
        eid = entity_id(doc, name, type_) if type_ else None
        return eid if eid in here else next(iter(here)) if len(here) == 1 else None

    grouped: dict[tuple, list] = defaultdict(list)
    for chunk, doc, sha, extractor, r in relations:
        relation = RELATIONS[r["relation"]]
        titled = r.get("title_endpoint")
        subject = endpoint(chunk, doc, r["source"], r["source_type"], titled == "source")
        literal = r.get("literal") if relation.literal else None
        target = None
        if not relation.literal and r.get("target"):
            target = endpoint(chunk, doc, r["target"], r.get("target_type"), titled == "target")
        if not subject or not (target or literal) or subject == target:
            dropped += 1
            continue
        if relation.symmetric and target < subject:
            subject, target = target, subject
        s = _statement(sha, r)
        # Two different verbs under OTHER are different relationships.
        verb = " ".join(s.raw_predicate.casefold().split()) if relation.name == "OTHER" else ""
        grouped[subject, relation.name, target, literal, r["polarity"], verb].append((s, chunk, doc, extractor, r))

    for (subject, relation, target, literal, polarity, verb), items in grouped.items():
        # One statement per evidence row, so that a read which sees only some rows counts them the same way.
        rows_of: dict[Statement, list] = defaultdict(list)
        distinct: dict[tuple, tuple] = {}
        for item in items:
            s, chunk, _, _, r = item
            key = (chunk, r["start"], r["end"], s._replace(confidence=0.0))
            if key not in distinct or _rank(item) < _rank(distinct[key]):
                distinct[key] = item
        for item in distinct.values():
            rows_of[item[0]].append(item)
        for label, statements in split_by_validity(relation, [item[0] for item in distinct.values()]):
            key = (subject, relation, target, literal, polarity)
            fact, known = facts.setdefault(aid := stable_id("ast", *key, verb, label), (Fact(aid, *key), []))
            known += statements
            for statement in set(statements):
                for s, chunk, doc, extractor, r in rows_of[statement]:
                    eid = _evidence_id(fact.id, chunk, r, s)
                    row = (eid, fact.id, chunk, doc, r["quote"], r["start"], r["end"], float(s.confidence), extractor, _origin(r))
                    evidence[(eid,)] = row
    return dropped


def _apply_diff(con: sqlite3.Connection, rows: _Rows) -> dict[str, dict[str, int]]:
    counts, obsolete = {}, {}
    for table, (columns, width) in _TABLES.items():
        names, wanted = ", ".join(f'"{c}"' for c in columns), rows[table]
        existing = {tuple(row)[:width]: tuple(row) for row in con.execute(f"SELECT {names} FROM {table}")}
        new = [row for key, row in wanted.items() if key not in existing]
        changed = [row for key, row in wanted.items() if key in existing and existing[key] != row]
        obsolete[table] = [key for key in existing if key not in wanted]
        where = " AND ".join(f'"{c}"=?' for c in columns[:width])
        con.executemany(f"INSERT INTO {table}({names}) VALUES({','.join('?' * len(columns))})", new)
        if changed:
            assign = ", ".join(f'"{c}"=?' for c in columns[width:])
            con.executemany(f"UPDATE {table} SET {assign} WHERE {where}", [row[width:] + row[:width] for row in changed])
        if table == "entities":
            renamed = [(row[0],) for row in changed if existing[row[:1]][2] != row[2]]
            con.executemany("DELETE FROM entity_vectors WHERE entity_id=?", renamed)
        counts[table] = {"inserted": len(new), "updated": len(changed), "deleted": len(obsolete[table]), "total": len(wanted)}
    for table in reversed(_TABLES):  # children first, so that no cascade touches a row that stays
        where = " AND ".join(f'"{c}"=?' for c in _TABLES[table][0][: _TABLES[table][1]])
        con.executemany(f"DELETE FROM {table} WHERE {where}", obsolete[table])
    return counts


@contextmanager
def _no_collection():
    """A rebuild creates many small objects and no reference cycles; searching for cycles took a quarter of its time.
    The switch is process-wide, and the caller's write transaction lets only one thread in at a time."""
    enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if enabled:
            gc.enable()


# ---------- reading ----------
class _Scope:
    """Everything one set of access groups can see at one index version, without quotes."""

    def __init__(self, key: str, groups: list[str]):
        self.key, self.groups = key, groups
        self.version = -1
        self.entities: dict[str, Entity] = {}
        self.norms: dict[str, set[str]] = {}
        self.assertions: dict[str, Assertion] = {}
        self.by_entity: dict[str, list[str]] = defaultdict(list)
        # Where this scope divides the evidence over periods differently from the stored rows:
        self.stored_ids: dict[str, set[str]] = {}  # assertion -> stored assertions its evidence rows belong to
        self.moved: dict[str, str] = {}  # evidence -> assertion
        self.conflicts: list[FactConflict] = []
        self.projection: Projection
        self.clusters: list[com.Cluster] = []
        self.communities: list[Community] | None = None
        self.vectors: np.ndarray | None = None


def _marks(values: Sequence[Any]) -> str:
    return ",".join("?" * len(values))


class SqliteGraphStore:
    def __init__(
        self,
        db: Database,
        embedder: Embedder,
        cache: Cache,
        llm: LLM | None = None,
        *,
        resolution: Strategy = "rules",
        community_algorithm: com.Algorithm = "leiden",
        max_cluster_size: int = com.MAX_CLUSTER_SIZE,
    ):
        self.db, self.embedder, self.cache, self.llm = db, embedder, cache, llm
        self.resolution: Strategy = resolution
        self.community_algorithm: com.Algorithm = community_algorithm
        self.max_cluster_size = max_cluster_size
        self.community_report: dict[str, int] = {}  # of the most recent build: communities, regenerated, reused, failed
        self._scopes: OrderedDict[str, _Scope] = OrderedDict()
        self._lock = threading.RLock()
        self._community_lock = threading.RLock()  # summaries may wait for a model; other reads must not
        self._upgrade()

    def _upgrade(self) -> None:
        """Derive the graph of a database written by other rules again before anything can read it."""

        def current(con: sqlite3.Connection) -> bool:
            row = con.execute("SELECT value FROM meta WHERE key='graph_rules'").fetchone()
            return row is not None and row[0] == RULES_VERSION

        with self.db.connect() as con:
            if current(con):
                return
        with self.db.write() as con:
            if current(con):  # another process was faster
                return
            for table, columns in _GROUP_TABLES.items():
                con.execute(f"DROP TABLE IF EXISTS {table}")
                con.execute(f"CREATE TABLE {table}({columns})")
            if "origin" not in {row["name"] for row in con.execute("PRAGMA table_info(evidence)")}:  # nor does schema.sql
                con.execute("ALTER TABLE evidence ADD COLUMN origin TEXT NOT NULL DEFAULT 'text'")
            con.execute("INSERT OR REPLACE INTO meta VALUES('graph_rules', ?)", (RULES_VERSION,))
            if con.execute("SELECT 1 FROM raw_extractions LIMIT 1").fetchone():
                self.rebuild(con)
                bump_index_version(con)

    def rebuild(self, con: sqlite3.Connection, touched_documents: set[str] | None = None) -> dict[str, Any]:
        """One document can change how names resolve anywhere in its group, so the whole graph is derived again and only the
        difference is written. `touched_documents` is accepted for the interface and never changes the result."""
        started = time.perf_counter()
        with _no_collection():
            rows, dropped = _derive(con, self.resolution)
            derived = time.perf_counter()
            counts = _apply_diff(con, rows)
        con.execute("DELETE FROM communities")  # summaries may repeat text of a deleted document
        done = time.perf_counter()
        return {
            **counts,
            "dropped": dropped,
            "timings_ms": {"derive": round((derived - started) * 1000, 2), "write": round((done - derived) * 1000, 2)},
        }

    # ----- snapshot -----
    def _scope(self, groups: frozenset[str]) -> _Scope:
        names = sorted(groups)
        key = json.dumps(names, ensure_ascii=False)  # unambiguous even if a group name contains a separator
        with self._lock, self.db.connect() as con:
            con.execute("BEGIN")  # version and content from one database snapshot
            version = int(con.execute("SELECT value FROM meta WHERE key='index_version'").fetchone()[0])
            scope = self._scopes.get(key)
            if scope is None or scope.version != version:
                scope = self._load(con, _Scope(key, names))
                scope.version = version
                for stale in [k for k, s in self._scopes.items() if s.version != version]:
                    del self._scopes[stale]
                self._scopes[key] = scope
            self._scopes.move_to_end(key)
            while len(self._scopes) > MAX_SCOPES:
                self._scopes.popitem(last=False)
            con.execute("COMMIT")
            return scope

    def _load(self, con: sqlite3.Connection, scope: _Scope) -> _Scope:
        visible = f"JOIN documents d ON d.id=x.document_id AND d.access_group IN ({_marks(scope.groups)})"
        surfaces: dict[str, Counter] = defaultdict(Counter)
        documents: dict[str, set[str]] = defaultdict(set)
        mention_edges = []
        for eid, surface, doc, chunk, n in con.execute(
            f"SELECT x.entity_id, x.surface, x.document_id, x.chunk_id, COUNT(*) FROM mentions x {visible} GROUP BY 1, 2, 3, 4",
            scope.groups,
        ):
            surfaces[eid][surface] += n
            documents[eid].add(doc)
            mention_edges.append((eid, chunk))
        types = dict(con.execute("SELECT id, type FROM entities").fetchall())
        names = {eid: canonical_surface(s, types[eid]) for eid, s in surfaces.items()}

        facts = self._load_facts(con, scope, visible)
        scope.conflicts = judge(facts, lambda e: types[e] == "LOCATION")
        for f in facts:
            scope.assertions[f.id] = Assertion(
                id=f.id, subject_id=f.subject_id, subject=names[f.subject_id], relation=f.relation, raw_predicate=f.raw_predicate,
                object_id=f.object_id, object=names[f.object_id] if f.object_id else f.literal or "", literal=f.object_id is None,
                polarity=f.polarity, role=f.role, valid_from=f.valid_from, valid_to=f.valid_to, status=f.status,
                confidence=f.confidence, support=f.support,
            )  # fmt: skip
            for eid in filter(None, (f.subject_id, f.object_id)):
                scope.by_entity[eid].append(f.id)

        linked = [f for f in facts if f.object_id and f.polarity == "positive"]
        chunks = [r[0] for r in con.execute(f"SELECT x.id FROM chunks x {visible} ORDER BY x.id", scope.groups)]
        scope.projection = Projection(
            sorted(names), chunks, [(f.id, f.subject_id, f.object_id, f.support) for f in linked], mention_edges
        )
        weights: dict[tuple[str, str], float] = defaultdict(float)
        for f in linked:
            weights[min(f.subject_id, f.object_id), max(f.subject_id, f.object_id)] += f.support
        # The algorithm is part of the stored scope key, so that an ablation never reads the other partition.
        scope.key += f"/{self.community_algorithm}/{self.max_cluster_size}"
        scope.clusters = com.detect(weights, scope.key, self.community_algorithm, self.max_cluster_size)
        community = {e: c.id for c in scope.clusters if c.level == 0 for e in c.members}
        for eid in sorted(names):
            scope.entities[eid] = Entity(
                id=eid, type=types[eid], name=names[eid], aliases=sorted(set(surfaces[eid]) - {names[eid]}),
                mention_count=surfaces[eid].total(), document_count=len(documents[eid]),
                degree=scope.projection.degree(eid), community_id=community.get(eid),
            )  # fmt: skip
            scope.norms[eid] = {normalise(s, types[eid]) for s in surfaces[eid]}
        return scope

    def _load_facts(self, con: sqlite3.Connection, scope: _Scope, visible: str) -> list[Fact]:
        seen: dict[str, list[tuple[str, str, str, float]]] = defaultdict(list)  # assertion -> (evidence, chunk, sha, confidence)
        sources: dict[str, set[str]] = defaultdict(set)  # assertion -> access groups
        for aid, group, *rest in con.execute(
            f"SELECT x.assertion_id, d.access_group, x.id, x.chunk_id, d.sha256, x.confidence FROM evidence x {visible}",
            scope.groups,
        ):
            seen[aid].append(tuple(rest))
            sources[aid].add(group)
        totals = dict(con.execute("SELECT assertion_id, COUNT(*) FROM evidence GROUP BY 1").fetchall())
        facts: dict[str, Fact] = {}
        periods: dict[tuple, list[str]] = defaultdict(list)  # one relationship -> its assertions
        for row in con.execute(
            "SELECT id, subject_id, relation, object_id, object_literal, polarity, raw_predicate, role, valid_from, valid_to "
            "FROM assertions ORDER BY id"
        ):
            if row["id"] in seen:
                fact = facts[row["id"]] = Fact(*row)
                fact.confidence, fact.support = combine_confidence((sha, c) for _, _, sha, c in seen[fact.id])
                if has_periods(fact.relation):
                    periods[tuple(row)[1:6]].append(fact.id)
        # Each group was divided into periods on its own, so a reader of several needs them divided over all they can see.
        joint = {key: ids for key, ids in periods.items() if len(set().union(*(sources[i] for i in ids))) > 1}
        # Where some evidence is hidden, wording, role and dates must come from the visible statements.
        partial = {aid for aid in facts if len(seen[aid]) < totals[aid]}
        said = self._statements(con, {aid: seen[aid] for aid in partial.union(*joint.values())})
        for aid in partial:
            facts[aid].describe([s for s, _ in said[aid]])
        for key, ids in joint.items():
            evidence: dict[Statement, list[tuple[str, str]]] = defaultdict(list)  # -> (evidence, stored assertion)
            for aid in ids:
                del facts[aid]
                for s, eid in said[aid]:
                    evidence[s].append((eid, aid))
            for label, statements in split_by_validity(key[1], [s for s, rows in evidence.items() for _ in rows]):
                fact = Fact(stable_id("ast", *key, "", label), *key)
                fact.describe(statements)
                facts[fact.id] = fact
                rows = [row for s in set(statements) for row in evidence[s]]
                scope.stored_ids[fact.id] = {aid for _, aid in rows}
                scope.moved.update((eid, fact.id) for eid, aid in rows if aid != fact.id)
        return [facts[aid] for aid in sorted(facts)]

    @staticmethod
    def _statements(
        con: sqlite3.Connection, rows: dict[str, list[tuple[str, str, str, float]]]
    ) -> dict[str, list[tuple[Statement, str]]]:
        """assertion -> (raw statement, evidence id) for evidence rows given as (evidence, chunk, sha256, confidence)."""
        wanted: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))  # chunk -> assertion -> evidence
        shas = {}
        for aid, evidence in rows.items():
            for eid, chunk, sha, confidence in evidence:
                wanted[chunk][aid][eid] = confidence
                shas[chunk] = sha
        out: dict[str, list[tuple[Statement, str]]] = defaultdict(list)
        if not wanted:
            return out
        for chunk, raw in con.execute(
            "SELECT chunk_id, relations_json FROM raw_extractions WHERE chunk_id IN (SELECT value FROM json_each(?))",
            (json.dumps(list(wanted)),),
        ):
            for r in json.loads(raw)["relations"]:
                s = _statement(shas[chunk], r)
                for aid, left in wanted[chunk].items():
                    eid = _evidence_id(aid, chunk, r, s)
                    if eid in left:
                        out[aid].append((s._replace(confidence=left.pop(eid)), eid))
        return out

    def _evidence(self, scope: _Scope, assertion_ids: Iterable[str]) -> dict[str, list[Evidence]]:
        wanted = set(assertion_ids)
        stored = {s for i in wanted for s in scope.stored_ids.get(i, (i,))}
        out: dict[str, list[Evidence]] = defaultdict(list)
        with self.db.connect() as con:
            for row in con.execute(
                "SELECT e.id, e.assertion_id, e.document_id, d.title AS document_title, e.chunk_id, c.page, c.section, e.quote, "
                "e.confidence, e.extractor, e.origin FROM evidence e JOIN documents d ON d.id=e.document_id JOIN chunks c ON c.id=e.chunk_id "
                f"WHERE e.assertion_id IN (SELECT value FROM json_each(?)) AND d.access_group IN ({_marks(scope.groups)}) "
                "ORDER BY e.confidence DESC, e.id",
                (json.dumps(list(stored)), *scope.groups),
            ):
                aid = scope.moved.get(row["id"], row["assertion_id"])
                if aid in wanted:
                    out[aid].append(Evidence(**{**dict(row), "assertion_id": aid}))
        return out

    def _with_evidence(self, scope: _Scope, ids: Iterable[str]) -> dict[str, Assertion]:
        """An assertion whose evidence was deleted since the snapshot is left out."""
        ids = list(ids)
        evidence = self._evidence(scope, ids)
        return {i: scope.assertions[i].model_copy(update={"evidence": evidence[i]}) for i in ids if i in evidence}

    # ----- entities -----
    def entities(self, groups: frozenset[str]) -> dict[str, Entity]:
        return dict(self._scope(groups).entities)

    def entity(self, entity_id: str, groups: frozenset[str]) -> Entity | None:
        return self._scope(groups).entities.get(entity_id)

    def search_entities(self, q: str, groups: frozenset[str], type: str | None = None, limit: int = 50) -> list[Entity]:
        scope = self._scope(groups)
        found = []
        for eid, e in scope.entities.items():
            if type and e.type != type:
                continue
            query = normalise(q, e.type)
            score = max((_match(query, n) for n in scope.norms[eid]), default=0) if query else 1
            if score:
                found.append((-score, -e.mention_count, e.name, eid))
        return [scope.entities[x[-1]] for x in sorted(found)[:limit]]

    def mentions(self, entity_id: str, groups: frozenset[str], limit: int = 50) -> list[dict[str, Any]]:
        names = sorted(groups)
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT m.document_id, d.title AS document_title, m.chunk_id, c.page, m.surface, "
                "substr(c.text, max(1, m.start + 1 - ?), m.end - max(0, m.start - ?) + ?) AS context "
                "FROM mentions m JOIN documents d ON d.id=m.document_id JOIN chunks c ON c.id=m.chunk_id "
                f"WHERE m.entity_id=? AND d.access_group IN ({_marks(names)}) ORDER BY d.title, d.id, c.ordinal, m.start LIMIT ?",
                (CONTEXT_CHARS, CONTEXT_CHARS, CONTEXT_CHARS, entity_id, *names, limit),
            )
            return [dict(r) for r in rows]

    def possible_same_as(self, entity_id: str, groups: frozenset[str]) -> list[dict[str, Any]]:
        """[{entity, score, reason}]: pairs the name rules could not decide, plus near names by embedding. Never merged."""
        scope = self._scope(groups)
        me = scope.entities.get(entity_id)
        if me is None:
            return []
        found: dict[str, tuple[float, str]] = {}
        if self.embedder.semantic:
            ids, vectors = self.entity_vectors(groups)
            similar = vectors @ vectors[ids.index(entity_id)]
            same_group = [type_group(scope.entities[i].type) == type_group(me.type) and i != entity_id for i in ids]
            similar = np.where(same_group, similar, -1.0)
            for j in np.argsort(-similar, kind="stable")[:MAX_SIMILAR]:
                if similar[j] >= SAME_AS_COSINE:
                    found[ids[j]] = (round(min(1.0, float(similar[j])), 4), "similar meaning of the names")
        with self.db.connect() as con:
            for a, b, score, reason in con.execute(  # the best link of the visible groups comes last and wins
                f"SELECT a_id, b_id, score, reason FROM possible_same_as WHERE ? IN (a_id, b_id) AND access_group IN "
                f"({_marks(scope.groups)}) ORDER BY score, reason",
                (entity_id, *scope.groups),
            ):
                found[b if a == entity_id else a] = (score, reason)
        ranked = sorted((-s, i, r) for i, (s, r) in found.items() if i in scope.entities)
        return [{"entity": scope.entities[i], "score": -s, "reason": r} for s, i, r in ranked]

    def entity_vectors(self, groups: frozenset[str]) -> tuple[list[str], np.ndarray]:
        """Vectors of the names this scope sees. Stored ones are used only when the stored name is the visible name."""
        scope = self._scope(groups)
        ids = list(scope.entities)
        if scope.vectors is None:
            with self.db.connect() as con:
                stored = {
                    r["id"]: (r["name"], r["vector"])
                    for r in con.execute(
                        "SELECT e.id, e.name, v.vector FROM entities e LEFT JOIN entity_vectors v "
                        "ON v.entity_id=e.id AND v.model=? AND v.dim=?",
                        (self.embedder.name, self.embedder.dim),
                    )
                }
            out = np.zeros((len(ids), self.embedder.dim), dtype=np.float32)
            missing = []
            for i, eid in enumerate(ids):
                name, blob = stored.get(eid, (None, None))
                if blob is not None and name == scope.entities[eid].name:
                    out[i] = np.frombuffer(blob, dtype="<f4")
                else:
                    missing.append(i)
            if missing:
                out[missing] = self.embedder.embed([scope.entities[ids[i]].name for i in missing])
                self._save_vectors(scope, [(ids[i], out[i]) for i in missing])
            scope.vectors = out
        return ids, scope.vectors

    def _save_vectors(self, scope: _Scope, vectors: list[tuple[str, np.ndarray]]) -> None:
        with self._quick_write(scope.version) as con:
            if con:
                con.executemany(
                    "INSERT OR REPLACE INTO entity_vectors SELECT id, ?, ?, ? FROM entities WHERE id=? AND name=?",
                    [
                        (self.embedder.name, self.embedder.dim, v.astype("<f4").tobytes(), i, scope.entities[i].name)
                        for i, v in vectors
                    ],
                )

    @contextmanager
    def _quick_write(self, version: int):
        """A write a read can do without: yields None when the database is busy or the index has moved on."""
        with self.db.connect() as con:
            con.execute("PRAGMA busy_timeout=250")
            try:
                con.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError:
                yield None
                return
            try:
                current = int(con.execute("SELECT value FROM meta WHERE key='index_version'").fetchone()[0])
                yield con if current == version else None
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise

    # ----- relationships -----
    def assertions(
        self,
        groups: frozenset[str],
        *,
        entity_ids: set[str] | None = None,
        ids: set[str] | None = None,
        relations: set[str] | None = None,
        with_evidence: bool = True,
    ) -> list[Assertion]:
        """Filters combine with AND. `entity_ids` matches either end."""
        scope = self._scope(groups)
        chosen: Iterable[str] = scope.assertions
        if entity_ids is not None:
            chosen = sorted({a for e in entity_ids for a in scope.by_entity.get(e, ())})
        if ids is not None:
            chosen = sorted(ids & set(chosen))
        if relations is not None:
            chosen = [a for a in chosen if scope.assertions[a].relation in relations]
        if with_evidence:
            return list(self._with_evidence(scope, chosen).values())
        return [scope.assertions[a].model_copy() for a in chosen]

    def conflicts(self, groups: frozenset[str], entity_ids: set[str] | None = None) -> list[Conflict]:
        scope = self._scope(groups)
        chosen = [
            c
            for c in scope.conflicts
            if entity_ids is None
            or any(e in entity_ids for a in c.fact_ids for e in (scope.assertions[a].subject_id, scope.assertions[a].object_id))
        ]
        full = self._with_evidence(scope, {a for c in chosen for a in c.fact_ids})
        return [
            Conflict(id=c.id, kind=c.kind, reason=REASONS[c.kind], assertions=[full[a] for a in c.fact_ids])
            for c in chosen
            if all(a in full for a in c.fact_ids)
        ]

    def projection(self, groups: frozenset[str]) -> Projection:
        return self._scope(groups).projection

    def neighborhood(self, entity_id: str, groups: frozenset[str], depth: int = 1, limit: int = 150) -> dict[str, Any]:
        """GraphView. Empty when the entity is not visible. Negative and literal statements are not edges."""
        scope = self._scope(groups)
        if entity_id not in scope.entities:
            return {"nodes": [], "edges": [], "truncated": False}
        graph = scope.projection
        kept, frontier, truncated = {entity_id: None}, [entity_id], False
        for _ in range(depth):
            support = Counter()
            for node in frontier:
                for other, assertion in graph.neighbors(node):
                    if other not in kept:
                        support[other] += scope.assertions[assertion].support
            ranked = sorted(support, key=lambda e: (-support[e], -graph.degree(e), e))
            frontier = ranked[: max(0, limit - len(kept))]
            truncated |= len(frontier) < len(ranked)
            kept.update(dict.fromkeys(frontier))
        edges = {a for n in kept for other, a in graph.neighbors(n) if other in kept}
        return {
            "nodes": [
                {"id": e.id, "name": e.name, "type": e.type, "degree": e.degree, "community_id": e.community_id,
                 "mention_count": e.mention_count}
                for e in (scope.entities[n] for n in kept)
            ],
            "edges": [
                {"id": a.id, "source": a.subject_id, "target": a.object_id, "relation": a.relation, "confidence": a.confidence,
                 "support": a.support, "status": a.status}
                for a in (scope.assertions[i] for i in sorted(edges))
            ],
            "truncated": truncated,
        }  # fmt: skip

    # ----- communities -----
    def communities(self, groups: frozenset[str], level: int | None = None) -> list[Community]:
        scope = self._scope(groups)
        with self._community_lock:
            if scope.communities is None:
                scope.communities = self._stored_communities(scope) or self._build_communities(scope)
        return [c.model_copy() for c in scope.communities if level is None or c.level == level]

    def _stored_communities(self, scope: _Scope) -> list[Community]:
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT * FROM communities WHERE scope_key=? AND graph_version=? ORDER BY level, id", (scope.key, scope.version)
            ).fetchall()
        # Without a model the stored text must not be a model's, and the other way round after one was configured.
        if self.llm is None and any(r["summary_kind"] == "llm" for r in rows):
            return []
        if self.llm is not None and any(r["summary_kind"] == "extractive" for r in rows):
            return []
        out = []
        for r in rows:
            members = json.loads(r["entity_ids_json"])
            out.append(
                Community(
                    id=r["id"], level=r["level"], parent_id=r["parent_id"], title=r["title"], summary=r["summary"],
                    summary_kind=r["summary_kind"], entity_ids=members, evidence_ids=json.loads(r["evidence_ids_json"]),
                    size=len(members),
                )
            )  # fmt: skip
        return out

    def _build_communities(self, scope: _Scope) -> list[Community]:
        report = Counter(communities=0, regenerated=0, reused=0, failed=0)
        inside: dict[str, list[str]] = {}
        for c in scope.clusters:
            members = set(c.members)
            touching = sorted({a for e in members for a in scope.by_entity[e]})
            ends = [(a, scope.assertions[a].subject_id, scope.assertions[a].object_id) for a in touching]
            inside[c.id] = [a for a, s, o in ends if s in members and (o is None or o in members)]
        full = self._with_evidence(scope, {a for ids in inside.values() for a in ids})
        out, rows = [], []
        for c in scope.clusters:
            facts = [full[a] for a in inside[c.id] if a in full]
            if not facts:
                continue
            names = {e: (scope.entities[e].name, scope.entities[e].type) for e in c.members}
            digest = com.content_hash(names, facts)
            summary = self._summarise(scope.groups, names, facts, digest, report)
            members = sorted(c.members, key=lambda e: (-scope.entities[e].degree, e))
            community = Community(
                id=c.id, level=c.level, parent_id=c.parent_id, title=summary["title"], summary=summary["summary"],
                summary_kind=summary["summary_kind"], entity_ids=members, evidence_ids=summary["evidence_ids"], size=len(members),
            )  # fmt: skip
            out.append(community)
            rows.append(
                (c.id, scope.key, c.level, c.parent_id, community.title, community.summary, community.summary_kind,
                 json.dumps(members), json.dumps(community.evidence_ids), digest, scope.version)
            )  # fmt: skip
        report["communities"] = len(out)
        self.community_report = dict(report)
        out.sort(key=lambda c: (c.level, c.id))
        with self._quick_write(scope.version) as con:
            if con:
                con.execute("DELETE FROM communities WHERE scope_key=?", (scope.key,))
                con.executemany(f"INSERT INTO communities VALUES({_marks(range(11))})", rows)
        return out

    def _summarise(self, groups: list[str], names: dict, facts: list[Assertion], digest: str, report: Counter) -> dict[str, Any]:
        def cached(method: str, compute: Callable[[], dict[str, Any]]) -> dict[str, Any]:
            value, hit = self.cache.get_or_compute(
                "community_summary",
                {"content": digest, "method": method},
                compute,
                scope=json.dumps(groups, ensure_ascii=False),
                deps=sorted({f"doc:{e.document_id}" for a in facts for e in a.evidence}),
            )
            report["reused" if hit else "regenerated"] += 1
            return value

        if self.llm is not None:
            try:
                return cached(com.summary_method(self.llm), lambda: com.llm_summary(self.llm, names, facts))
            except Exception:  # any provider failure: the extractive summary is always available
                report["failed"] += 1
        return cached(com.summary_method(None), lambda: com.extractive_summary(names, facts))

    # ----- integrity -----
    def validate(self) -> list[str]:
        """Problems by row id. Never contains document text."""
        problems = []
        with self.db.connect() as con:
            con.execute("BEGIN")
            problems += [f"{r[0]}: broken reference to {r[2]} (rowid {r[1]})" for r in con.execute("PRAGMA foreign_key_check")]
            for table, text in (("mentions", "surface"), ("evidence", "quote")):
                for r in con.execute(
                    f'SELECT x.id, x.{text}, x.start, x."end", x.document_id, c.document_id, c.text FROM {table} x '
                    "JOIN chunks c ON c.id=x.chunk_id"
                ):
                    if not r[1] or r[6][r[2] : r[3]] != r[1]:
                        problems.append(f"{table} {r[0]}: {text} is not the chunk text at its offsets")
                    if r[4] != r[5]:
                        problems.append(f"{table} {r[0]}: document differs from the chunk's document")
            for message, sql in _CHECKS.items():
                problems += [f"{r[0]}: {message}" for r in con.execute(sql)]
            symmetric = [r.name for r in RELATIONS.values() if r.symmetric]
            problems += [
                f"{r[0]}: symmetric relation is not stored in id order"
                for r in con.execute(
                    f"SELECT id FROM assertions WHERE relation IN ({_marks(symmetric)}) AND subject_id > object_id", symmetric
                )
            ]
        return problems


_CHECKS = {
    "entity without a mention": "SELECT id FROM entities WHERE id NOT IN (SELECT entity_id FROM mentions)",
    "assertion without evidence": "SELECT id FROM assertions WHERE id NOT IN (SELECT assertion_id FROM evidence)",
    "assertion needs exactly one of object and literal": "SELECT id FROM assertions WHERE (object_id IS NULL) = (object_literal IS NULL)",
    "evidence chunk does not mention both ends": (
        "SELECT e.id FROM evidence e JOIN assertions a ON a.id=e.assertion_id WHERE e.origin='text' AND ("
        "NOT EXISTS (SELECT 1 FROM mentions m WHERE m.chunk_id=e.chunk_id AND m.entity_id=a.subject_id) OR (a.object_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM mentions m WHERE m.chunk_id=e.chunk_id AND m.entity_id=a.object_id)))"
    ),
    "document of a title reference does not mention both ends": (
        "SELECT e.id FROM evidence e JOIN assertions a ON a.id=e.assertion_id WHERE e.origin!='text' AND ("
        "NOT EXISTS (SELECT 1 FROM mentions m WHERE m.document_id=e.document_id AND m.entity_id=a.subject_id) "
        "OR (a.object_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM mentions m WHERE m.document_id=e.document_id AND m.entity_id=a.object_id)))"
    ),
}


def _match(query: str, name: str) -> int:
    if query == name:
        return 4
    if name.startswith(query):
        return 3
    return 2 if f" {query}" in name else 1 if query in name else 0
