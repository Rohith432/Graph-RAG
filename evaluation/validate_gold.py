"""Check the gold files against the sources and the ontology: python -m evaluation.validate_gold"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from graphrag.ontology import ENTITY_TYPES, RELATIONS, signature_ok  # noqa: E402

from .corpus_text import GOLD, SOURCES, documents, normalise, read_jsonl, source_text  # noqa: E402

MODALITIES = {"asserted", "planned", "rumour", "injected"}
QUESTION_TYPES = {"single_fact", "two_hop", "three_hop", "alias", "global", "conflicting", "temporal", "unanswerable"}


def load() -> dict[str, Any]:
    return {
        "documents": documents(),
        "entities": read_jsonl(GOLD / "entities.jsonl"),
        "clusters": {row["id"]: row for row in read_jsonl(GOLD / "clusters.jsonl")},
        "relations": read_jsonl(GOLD / "relations.jsonl"),
        "questions": {split: read_jsonl(GOLD / f"questions_{split}.jsonl") for split in ("dev", "test")},
    }


def problems(gold: dict[str, Any]) -> list[str]:
    found: list[str] = []
    docs, clusters = gold["documents"], gold["clusters"]
    texts = {doc_id: source_text(doc["source"]) for doc_id, doc in docs.items()}
    if {doc["source"] for doc in docs.values()} != {path.name for path in SOURCES.iterdir()}:
        found.append("documents.jsonl and sources/ differ")

    def quote_ok(where: str, document: str, quote: str) -> None:
        if not quote or document not in texts or quote not in texts[document]:
            found.append(f"{where}: quote is not verbatim in {document}")

    present: dict[str, set[str]] = defaultdict(set)
    for row in gold["entities"]:
        where = f"entity {row['document']}/{row['entity']}"
        present[row["document"]].add(row["entity"])
        cluster = clusters.get(row["entity"])
        if row["type"] not in ENTITY_TYPES or not cluster or cluster["type"] != row["type"]:
            found.append(f"{where}: bad type or cluster")
        for name in [row["name"], *row["aliases"]]:
            if f" {normalise(name)} " not in f" {normalise(texts[row['document']])} ":
                found.append(f"{where}: surface form {name!r} is not in the document")
    for cluster in clusters.values():
        if set(cluster["documents"]) != {doc for doc, ids in present.items() if cluster["id"] in ids}:
            found.append(f"cluster {cluster['id']}: documents differ from entities.jsonl")

    seen = set()
    for row in gold["relations"]:
        ends = (row["source"], row["relation"], row["target"] or row["literal"])
        where = f"relation {row['document']}/{' '.join(map(str, ends))}"
        quote_ok(where, row["document"], row["quote"])
        for end in filter(None, (row["source"], row["target"])):
            if end not in present[row["document"]]:
                found.append(f"{where}: {end} is not an entity of the document")
        target_type = clusters[row["target"]]["type"] if row["target"] else None
        if not signature_ok(row["relation"], clusters[row["source"]]["type"], target_type):
            found.append(f"{where}: does not fit the ontology signature")
        if bool(row["literal"]) != RELATIONS[row["relation"]].literal or row["modality"] not in MODALITIES:
            found.append(f"{where}: bad literal or modality")
        key = (row["document"], *ends, row["polarity"], row["modality"], row["valid_from"])
        if key in seen:
            found.append(f"{where}: duplicate")
        seen.add(key)

    positive = {(r["source"], r["relation"], r["target"] or r["literal"], r["polarity"]) for r in gold["relations"]}
    ids, quotes = Counter(), defaultdict(set)
    for split, questions in gold["questions"].items():
        for q in questions:
            where = f"question {q['id']}"
            ids[q["id"]] += 1
            if q["split"] != split or q["type"] not in QUESTION_TYPES:
                found.append(f"{where}: bad split or type")
            if q["answerable"] != bool(q["answers"]) or q["answerable"] != bool(q["evidence"]):
                found.append(f"{where}: answerable flag disagrees with answers or evidence")
            if {e["fact"] for e in q["evidence"]} != set(range(len({e["fact"] for e in q["evidence"]}))):
                found.append(f"{where}: facts are not numbered from 0")
            for e in q["evidence"]:
                quote_ok(where, e["document"], e["quote"])
                quotes[e["document"], e["quote"]].add(split)
                if docs[e["document"]]["access_group"] not in q["groups"]:
                    found.append(f"{where}: evidence is outside the reader's groups")
            evidence = normalise(" ".join(e["quote"] for e in q["evidence"]))
            for aliases in q["answers"]:
                if not any(f" {normalise(a)} " in f" {evidence} " for a in aliases) and aliases[0] != "No":
                    found.append(f"{where}: answer {aliases[0]!r} is not in its evidence")
            for edge in q["path"]:
                if (edge["source"], edge["relation"], edge["target"] or edge["literal"], edge["polarity"]) not in positive:
                    found.append(f"{where}: path edge {edge['source']} {edge['relation']} is not in relations.jsonl")
    found += [f"question {q}: duplicate id" for q, n in ids.items() if n > 1]
    found += [f"evidence shared by dev and test in {key[0]}" for key, splits in quotes.items() if len(splits) > 1]
    return found


def statistics(gold: dict[str, Any]) -> dict[str, Any]:
    docs, relations = gold["documents"], gold["relations"]
    asserted = [r for r in relations if r["polarity"] == "positive" and r["modality"] == "asserted"]
    return {
        "documents": len(docs),
        "documents_by_split": Counter(d["split"] for d in docs.values()),
        "words": sum(len(source_text(d["source"]).split()) for d in docs.values()),
        "entity_rows": len(gold["entities"]),
        "entity_rows_required": sum(not e["optional"] for e in gold["entities"]),
        "entity_clusters": len(gold["clusters"]),
        "clusters_in_several_documents": sum(len(c["documents"]) > 1 for c in gold["clusters"].values()),
        "relation_rows": len(relations),
        "relations_required": sum(not r["optional"] for r in asserted),
        "relations_optional": sum(r["optional"] for r in asserted),
        "relations_negative": sum(r["polarity"] == "negative" for r in relations),
        "relations_by_modality": Counter(r["modality"] for r in relations),
        "required_with_both_names_in_the_sentence": sum(r["endpoints_in_quote"] and not r["optional"] for r in asserted),
        "questions": {split: Counter(q["type"] for q in qs) for split, qs in gold["questions"].items()},
    }


if __name__ == "__main__":
    data = load()
    errors = problems(data)
    for name, value in statistics(data).items():
        print(f"{name}: {dict(value) if isinstance(value, dict) else value}")
    print("\n".join(errors) or "no problems")
    sys.exit(bool(errors))
