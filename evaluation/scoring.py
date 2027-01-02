"""Turn what the application produced into metric values. Uses only plain data from adapter.System and the gold files."""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean, median
from typing import Any

from . import metrics as m
from .adapter import TOP_K, Reply, System
from .corpus_text import GOLD as GOLD_DIR
from .corpus_text import documents, normalise, read_jsonl

ALL_GROUPS = ["default", "restricted"]
SYMMETRIC = {"PARTNERS_WITH", "COMPETES_WITH"}
OCR_DOCUMENTS = {doc_id for doc_id, doc in documents().items() if doc["format"] == "scan"}
KS = (1, 5, 10)


# ---------- graph quality ----------
def _triple(source: Any, relation: str, target: Any) -> tuple:
    return (*sorted((source, target), key=str), relation) if relation in SYMMETRIC else (source, target, relation)


def _implied(source: Any, relation: str, target: Any) -> set[tuple]:
    """Weaker statements that follow from a gold relation. Predicting them is neither rewarded nor punished."""
    rules = {
        "HAS_CEO": [(target, "LEADS", source), (target, "WORKS_FOR", source)],
        "LEADS": [(source, "WORKS_FOR", target)],
        "ACQUIRED": [(target, "SUBSIDIARY_OF", source)],
        "HEADQUARTERED_IN": [(source, "LOCATED_IN", target)],
        "DEPENDS_ON": [(source, "USES", target)],
    }
    return {_triple(*edge) for edge in rules.get(relation, [])}


def _entities(
    system_rows: list[dict], gold_rows: list[dict], *, partial: bool, typed: bool
) -> tuple[dict[str, str], tuple[int, int, int]]:
    """Match the graph entities mentioned in one document one-to-one with its gold entities."""
    names = {g["entity"]: [g["name"], *g["aliases"]] for g in gold_rows}
    types, optional = {g["entity"]: g["type"] for g in gold_rows}, {g["entity"] for g in gold_rows if g["optional"]}
    surfaces: dict[str, list[str]] = defaultdict(list)
    kinds = {}
    for row in system_rows:
        surfaces[row["entity"]].append(row["surface"])
        kinds[row["entity"]] = row["type"]
    matched: dict[str, str] = {}
    for entity, forms in surfaces.items():
        votes = Counter(hit for form in forms if (hit := m.resolve(form, names, partial=partial)) is not None)
        if votes:
            matched[entity] = votes.most_common(1)[0][0]
    right = {gold for entity, gold in matched.items() if not typed or kinds[entity] == types[gold]}
    skipped = sum(gold in optional for gold in matched.values())
    return matched, (len(right - optional), len(surfaces) - skipped, len(names) - len(optional))


def _relations(found: list[tuple], gold_rows: list[dict], *, typed: bool) -> tuple[int, int, int]:
    def key(source: Any, relation: str, target: Any) -> Any:
        return _triple(source, relation, target) if typed else frozenset((source, target))

    required, ignore = set(), set()
    for row in gold_rows:
        edge = (row["source"], row["relation"], row["target"] or row["literal"])
        if row["polarity"] == "positive" and row["modality"] == "asserted":
            (ignore if row["optional"] else required).add(key(*edge))
            if typed:
                ignore |= _implied(*edge)
    predicted = {key(*edge) for edge in found if not typed or edge[1] != "OTHER"}
    return m.set_counts(predicted, required, ignore)


def score_graph(system: System, split: str) -> dict[str, Any]:
    gold_entities, gold_relations = defaultdict(list), defaultdict(list)
    for row in read_jsonl(GOLD_DIR / "entities.jsonl"):
        gold_entities[row["document"]].append(row)
    for row in read_jsonl(GOLD_DIR / "relations.jsonl"):
        gold_relations[row["document"]].append(row)
    chosen = [doc_id for doc_id, doc in documents().items() if doc["split"] == split]
    mentions, assertions, chunks = system.mentions(), system.assertions(ALL_GROUPS), system.chunks()
    by_document = defaultdict(list)
    for row in mentions:
        by_document[row["document"]].append(row)

    counts: dict[str, list] = defaultdict(list)
    traps = Counter()
    sentence_found = sentence_total = negatives_found = negatives_total = other = 0
    duplicates: dict[str, Counter] = defaultdict(Counter)
    for doc_id in chosen:
        names = {g["entity"]: [g["name"], *g["aliases"]] for g in gold_entities[doc_id]}
        for label, partial, typed in (("strict", False, True), ("relaxed", True, True), ("untyped", False, False)):
            matched, result = _entities(by_document[doc_id], gold_entities[doc_id], partial=partial, typed=typed)
            counts[f"entity_{label}"].append(result)
            if label == "strict":
                for entity, gold in matched.items():
                    duplicates[entity][gold] += 1

            def end(entity_id: str | None, name: str, matched=matched, partial=partial, names=names) -> Any:
                return matched.get(entity_id) or m.resolve(name, names, partial=partial) or f"?{normalise(name)}"

            edges: dict[str, set] = defaultdict(set)
            for a in assertions:
                if any(system.documents[e.document_id] == doc_id for e in a.evidence):
                    literals = [
                        g["literal"] for g in gold_relations[doc_id] if g["literal"] and a.object.startswith(g["literal"])
                    ]
                    target = (literals or [a.object])[0] if a.literal else end(a.object_id, a.object)
                    edges[a.polarity].add((end(a.subject_id, a.subject), a.relation, target))
            counts[f"relation_{label}"].append(_relations(list(edges["positive"]), gold_relations[doc_id], typed=typed))
            if label != "strict":
                continue
            positive = {_triple(*edge) for edge in edges["positive"]}
            negative = {_triple(*edge) for edge in edges["negative"]}
            other += sum(edge[1] == "OTHER" for edge in edges["positive"])
            for g in gold_relations[doc_id]:
                triple = _triple(g["source"], g["relation"], g["target"] or g["literal"])
                kind = "negated" if g["polarity"] == "negative" else g["modality"]
                if kind != "asserted":
                    traps[f"{kind}_total"] += 1
                    traps[f"{kind}_asserted_as_fact"] += triple in positive
                if kind == "negated" and not g["optional"]:
                    negatives_total += 1
                    negatives_found += triple in negative
                if kind == "asserted" and not g["optional"] and g["endpoints_in_quote"]:
                    sentence_total += 1
                    sentence_found += triple in positive

    names_by_document = {doc: {g["entity"]: [g["name"], *g["aliases"]] for g in rows} for doc, rows in gold_entities.items()}
    truth, ours, exact = {}, {}, {}
    for row in mentions:
        if row["document"] in chosen and (gold := m.resolve(row["surface"], names_by_document[row["document"]])) is not None:
            truth[row["id"]], ours[row["id"]] = gold, row["entity"]
            exact[row["id"]] = (row["type"], normalise(row["surface"]))
    provenance = [
        [(e.quote, chunks[e.chunk_id][1]) for e in a.evidence]
        for a in assertions if any(system.documents[e.document_id] in chosen for e in a.evidence)
    ]  # fmt: skip
    return {
        "documents": len(chosen),
        "extraction": {name: m.micro(rows)._asdict() for name, rows in counts.items()},
        "relation_recall_when_both_names_are_in_the_sentence": sentence_found / max(sentence_total, 1),
        "negated_recall": negatives_found / max(negatives_total, 1),
        "other_relations_not_scored": other,
        "traps": dict(traps),
        "resolution": {
            "scored_mentions": len(truth),
            "system": {"pairwise": m.pairwise(ours, truth)._asdict(), "b_cubed": m.b_cubed(ours, truth)._asdict()},
            "exact_name_baseline": {"pairwise": m.pairwise(exact, truth)._asdict(), "b_cubed": m.b_cubed(exact, truth)._asdict()},
            "duplicate_entity_rate": m.duplicate_entity_rate({e: votes.most_common(1)[0][0] for e, votes in duplicates.items()}),
        },
        "provenance_coverage": m.provenance_coverage(provenance),
        "whole_graph": {
            "chunks": len(chunks), "entities": len({r["entity"] for r in mentions}), "assertions": len(assertions),
            **system.graph_state(ALL_GROUPS),
        },
    }  # fmt: skip


# ---------- questions ----------
class Evidence:
    """Gold facts mapped onto the chunks of one index."""

    def __init__(self, system: System, questions: list[dict[str, Any]]):
        self.chunks = system.chunks()
        by_document = defaultdict(list)
        for chunk_id, (document, _) in self.chunks.items():
            by_document[document].append(chunk_id)
        self.facts: dict[str, dict[str, set[int]]] = {}
        self.unmapped: list[str] = []
        for q in questions:
            near = [c for document in {e["document"] for e in q["evidence"]} for c in by_document[document]]
            self.facts[q["id"]] = {
                c: found for c in near if (found := m.facts_in(*self.chunks[c], q["evidence"], OCR_DOCUMENTS))
            }  # fmt: skip
            covered = set().union(*self.facts[q["id"]].values())
            self.unmapped += [f"{q['id']}/{fact}" for fact in sorted({e["fact"] for e in q["evidence"]} - covered)]


def score_retrieval(q: dict[str, Any], reply: Reply, evidence: Evidence) -> dict[str, float]:
    gold, count = evidence.facts[q["id"]], len({e["fact"] for e in q["evidence"]})
    ranking = [gold.get(item.chunk.id, set()) for item in reply.retrieval.chunks]
    row = {"mrr@10": m.reciprocal_rank(ranking, 10)}
    for k in KS:
        row |= {
            f"recall@{k}": m.recall_at(ranking, count, k), f"precision@{k}": m.precision_at(ranking, k),
            f"hit@{k}": m.hit_at(ranking, k), f"ndcg@{k}": m.ndcg_at(ranking, list(gold.values()), k),
            f"all_evidence@{k}": m.all_evidence_at(ranking, count, k),
        }  # fmt: skip
    return row


def score_path(q: dict[str, Any], reply: Reply, names: dict[str, list[str]]) -> dict[str, float]:
    """Edges of the best returned path against the gold path, with direction and relation type."""

    def edge(a: Any) -> tuple:
        target = a.object if a.literal else m.resolve(a.object, names) or a.object
        return (*_triple(m.resolve(a.subject, names) or a.subject, a.relation, target), a.polarity)

    gold = {(*_triple(e["source"], e["relation"], e["target"] or e["literal"]), e["polarity"]) for e in q["path"]}
    score = m.path_prf([{edge(a) for a in path.assertions} for path in reply.retrieval.paths], gold)
    return {
        "path_precision": score.precision,
        "path_recall": score.recall,
        "path_f1": score.f1,
        "path_exact": float(score.f1 == 1),
    }


def score_answer(q: dict[str, Any], reply: Reply, system: System, evidence: Evidence) -> dict[str, float]:
    """Answer and citation quality. Abstaining on an answerable question scores zero."""
    answer, facts = reply.answer, len({e["fact"] for e in q["evidence"]})
    result = reply.retrieval
    retrieved = {item.chunk.id: item.chunk.text for item in result.chunks}
    shown = {e.chunk_id for a in [*result.assertions, *(a for path in result.paths for a in path.assertions)] for e in a.evidence}
    if shown - set(retrieved):  # relationship evidence is part of the returned result too
        retrieved |= {chunk: text for chunk, (_, text) in system.chunks().items() if chunk in shown}
    row = {"abstained": float(answer.abstained)}
    if answer.citations:
        row["citation_validity"] = m.citation_validity([(c.chunk_id, c.quote) for c in answer.citations], retrieved)
    if not q["answerable"]:
        return row
    given = "" if answer.abstained else answer.text
    cited = [(system.documents[c.document_id], c.quote) for c in answer.citations if not answer.abstained]
    score = m.citation_prf(cited, q["evidence"], OCR_DOCUMENTS)
    chunk_facts = set().union(*(evidence.facts[q["id"]].get(c.chunk_id, set()) for c in answer.citations if not answer.abstained))
    row |= {
        "containment": m.answer_containment(given, q["answers"]), "token_f1": m.token_f1(given, q["answers"]),
        "citation_recall": score.recall, "evidence_coverage": len(chunk_facts) / facts, "answer_words": float(len(given.split())),
    }  # fmt: skip
    if len(q["answers"]) == 1:
        row["exact_match"] = m.exact_match(given, q["answers"])
    if cited:
        row["citation_precision"] = score.precision
    return row


def leaks(q: dict[str, Any], reply: Reply, system: System) -> int:
    """Retrieved or cited items from documents outside the reader's groups."""
    docs = documents()

    def hidden(document_id: str) -> bool:
        gold = docs.get(system.documents[document_id])
        return gold is not None and gold["access_group"] not in q["groups"]

    r = reply.retrieval
    graph = [*r.assertions, *(a for path in r.paths for a in path.assertions)]
    seen = [item.chunk.document_id for item in r.chunks] + [e.document_id for a in graph for e in a.evidence]
    return sum(map(hidden, seen + [c.document_id for c in (reply.answer.citations if reply.answer else [])]))


# ---------- summaries ----------
def average(rows: list[dict[str, float]]) -> dict[str, float]:
    """Mean of each metric over the questions for which it is defined, with the count when that is not all of them."""
    out: dict[str, float] = {}
    for name in dict.fromkeys(key for row in rows for key in row):
        values = [row[name] for row in rows if name in row]
        out[name] = mean(values)
        if len(values) < len(rows):
            out[f"{name}_n"] = len(values)
    return out


def latency(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {"p50_ms": median(ordered), "p95_ms": ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]}


def compare(
    runs: dict[str, dict[str, dict[str, float]]],
    baseline: str,
    challengers: list[str],
    metric: str,
    clusters: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Paired per-question difference of each challenger from the baseline, Holm-adjusted over the challengers.
    `clusters` (question id -> conversation) makes whole conversations the unit of resampling."""
    out: dict[str, Any] = {}
    for name in challengers:
        ids = [i for i in runs[baseline] if metric in runs[baseline][i] and metric in runs[name][i]]
        a, b = ([runs[run][i][metric] for i in ids] for run in (name, baseline))
        if clusters is None:
            out[name] = {"n": len(ids), **m.paired_bootstrap(a, b), "p": m.paired_randomisation(a, b)}
            continue
        groups = [clusters[i] for i in ids]
        sums = [
            [sum(v for v, g in zip(values, groups, strict=True) if g == group) for group in dict.fromkeys(groups)]
            for values in (a, b)
        ]
        out[name] = {"n": len(ids), **m.cluster_bootstrap(a, b, groups), "p": m.paired_randomisation(*sums)}
    for name, p in m.holm({name: row["p"] for name, row in out.items()}).items():
        out[name]["p_holm"] = p
    return out


__all__ = ["ALL_GROUPS", "TOP_K", "Evidence", "average", "compare", "latency", "leaks", "score_answer", "score_graph",
           "score_path", "score_retrieval"]  # fmt: skip
