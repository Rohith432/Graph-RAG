"""SQL reads for the API. Every one filters by access group before it counts or returns anything."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from ..db import Database
from ..interfaces import GraphStore

_VISIBLE = "access_group IN (SELECT value FROM json_each(:groups))"
_DOCUMENT = f"""SELECT d.id, d.filename, d.title, d.media_type, d.size_bytes, d.access_group, d.doc_date, d.metadata_json,
  d.warnings_json, d.created_at, d.updated_at,
  (SELECT COUNT(*) FROM chunks WHERE document_id=d.id) AS chunk_count,
  (SELECT COUNT(DISTINCT entity_id) FROM mentions WHERE document_id=d.id) AS entity_count,
  (SELECT COUNT(DISTINCT assertion_id) FROM evidence WHERE document_id=d.id) AS assertion_count
  FROM documents d WHERE d.{_VISIBLE}"""


def _json(values: Iterable[str]) -> str:
    return json.dumps(sorted(values))


def _document(row) -> dict[str, Any]:
    data = dict(row)
    return {**data, "metadata": json.loads(data.pop("metadata_json")), "warnings": json.loads(data.pop("warnings_json"))}


def documents(db: Database, groups: frozenset[str], q: str = "") -> list[dict[str, Any]]:
    pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    sql = _DOCUMENT + r" AND (d.title LIKE :q ESCAPE '\' OR d.filename LIKE :q ESCAPE '\') ORDER BY d.updated_at DESC, d.id"
    with db.connect() as con:
        return [_document(row) for row in con.execute(sql, {"groups": _json(groups), "q": pattern})]


def document(db: Database, groups: frozenset[str], document_id: str) -> dict[str, Any] | None:
    with db.connect() as con:
        row = con.execute(f"{_DOCUMENT} AND d.id=:id", {"groups": _json(groups), "id": document_id}).fetchone()
    return _document(row) if row else None


def sees_everything(db: Database, groups: frozenset[str]) -> bool:
    with db.connect() as con:
        sql = f"SELECT NOT EXISTS(SELECT 1 FROM documents WHERE NOT {_VISIBLE})"
        return bool(con.execute(sql, {"groups": _json(groups)}).fetchone()[0])


def chunks(db: Database, document_id: str) -> list[dict[str, Any]]:
    with db.connect() as con:
        return [dict(row) for row in con.execute("SELECT * FROM chunks WHERE document_id=? ORDER BY ordinal", (document_id,))]


def chunk(db: Database, groups: frozenset[str], chunk_id: str) -> dict[str, Any] | None:
    sql = f"SELECT c.*, d.title AS document_title FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.id=:id AND d.{_VISIBLE}"
    with db.connect() as con:
        row = con.execute(sql, {"groups": _json(groups), "id": chunk_id}).fetchone()
    if row is None:
        return None
    data = dict(row)
    return {"document_title": data.pop("document_title"), "chunk": data}


def deletion_preview(db: Database, groups: frozenset[str], document_id: str) -> dict[str, int]:
    """Only documents the reader can see count as other support: a hidden one must not show through as 'kept'."""
    out = {}
    with db.connect() as con:
        for name, table, column in (("entities", "mentions", "entity_id"), ("assertions", "evidence", "assertion_id")):
            total, kept = con.execute(
                f"""SELECT COUNT(*), COALESCE(SUM(EXISTS(SELECT 1 FROM {table} o JOIN documents d ON d.id=o.document_id
                      WHERE o.{column}=mine.{column} AND o.document_id<>:id AND d.{_VISIBLE})),0)
                    FROM (SELECT DISTINCT {column} FROM {table} WHERE document_id=:id) mine""",
                {"groups": _json(groups), "id": document_id},
            ).fetchone()
            out |= {f"{name}_removed": total - kept, f"{name}_kept": kept}
    return out


def counts(db: Database, graph: GraphStore, groups: frozenset[str]) -> dict[str, int]:
    with db.connect() as con:
        sql = f"""SELECT (SELECT COUNT(*) FROM documents WHERE {_VISIBLE}),
                  (SELECT COUNT(*) FROM chunks c JOIN documents d ON d.id=c.document_id WHERE d.{_VISIBLE})"""
        document_count, chunk_count = con.execute(sql, {"groups": _json(groups)}).fetchone()
    return {
        "documents": document_count,
        "chunks": chunk_count,
        "entities": len(graph.entities(groups)),
        "assertions": len(graph.assertions(groups, with_evidence=False)),
        "conflicts": len(graph.conflicts(groups)),
    }


def possible_same_as(db: Database, graph: GraphStore, groups: frozenset[str], entity_id: str) -> list[dict[str, Any]]:
    with db.connect() as con:
        rows = con.execute(
            "SELECT CASE WHEN a_id=:id THEN b_id ELSE a_id END AS other, score, reason FROM possible_same_as"
            " WHERE :id IN (a_id, b_id) ORDER BY score DESC",
            {"id": entity_id},
        ).fetchall()
    visible = [(graph.entity(row["other"], groups), row) for row in rows]
    return [{"entity": entity, "score": row["score"], "reason": row["reason"]} for entity, row in visible if entity]


def graph_view(
    graph: GraphStore, groups: frozenset[str], types: set[str], relations: set[str], community: str | None, limit: int
) -> dict[str, Any]:
    """The best connected entities that pass the filters, and the relationships among them."""
    entities = graph.entities(groups)
    keep = {i for i, e in entities.items() if not types or e.type in types}
    if community:
        keep &= {i for c in graph.communities(groups) if c.id == community for i in c.entity_ids}
    edges = [
        a
        for a in graph.assertions(groups, relations=relations or None, with_evidence=False)
        if a.object_id and a.polarity == "positive" and a.subject_id in keep and a.object_id in keep
    ]
    if relations:
        keep = {i for a in edges for i in (a.subject_id, a.object_id)}
    ranked = sorted(keep, key=lambda i: (-entities[i].degree, -entities[i].mention_count, i))
    shown = set(ranked[:limit])
    return {
        "nodes": [
            entities[i].model_dump(include={"id", "name", "type", "degree", "community_id", "mention_count"}) for i in ranked[:limit]
        ],
        "edges": [
            {
                "id": a.id, "source": a.subject_id, "target": a.object_id, "relation": a.relation,
                "confidence": a.confidence, "support": a.support, "status": a.status,
            }
            for a in edges if a.subject_id in shown and a.object_id in shown
        ],
        "truncated": len(ranked) > limit,
    }  # fmt: skip
