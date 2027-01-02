"""Check the gold files against the sources and the ontology: python -m evaluation.validate_gold [--suite PATH]"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, get_args

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from graphrag.models import Gate, Route  # noqa: E402
from graphrag.ontology import ENTITY_TYPES, RELATIONS, signature_ok  # noqa: E402
from rapidfuzz import fuzz, process  # noqa: E402

from .corpus_text import (  # noqa: E402
    ROOT,
    documents,
    gold_rows,
    named_entities,
    normalise,
    source_text,
    sources,
    use_suite,
)

MODALITIES = {"asserted", "planned", "rumour", "injected"}
QUESTION_TYPES = {"single_fact", "two_hop", "three_hop", "alias", "global", "conflicting", "temporal", "unanswerable"}
SPLITS = ("dev", "test")
GATES = set(get_args(Gate))
ROUTES = set(get_args(Route))
REFERENCES = {
    "first",
    "pronoun",
    "ellipsis",
    "noun_phrase",
    "user_fact",
    "clarification",
    "ambiguous",
    "return",
    "switch",
    "standalone",
}
FORMS = {"fact", "list", "count", "comparison", "unanswerable", "clarify"}
TOO_SIMILAR = 80  # word-order-free similarity (0 to 100) that counts as a near-duplicate across the splits


def load() -> dict[str, Any]:
    return {
        "documents": documents(),
        "entities": gold_rows("entities"),
        "clusters": {row["id"]: row for row in gold_rows("clusters")},
        "relations": gold_rows("relations"),
        "questions": {split: gold_rows(f"questions_{split}") for split in SPLITS},
        "lists": {split: gold_rows(f"lists_{split}") for split in SPLITS},
        "intents": {split: gold_rows(f"intents_{split}") for split in SPLITS},
        "conversations": {split: gold_rows(f"conversations_{split}") for split in SPLITS},
    }


def _near_duplicates(what: str, texts: dict[str, list[str]]) -> list[str]:
    dev, test = ([normalise(text) for text in texts[split]] for split in SPLITS)
    if not dev or not test:
        return []
    scores = process.cdist(dev, test, scorer=fuzz.token_sort_ratio)
    return [
        f"{what}: dev and test share a near-duplicate: {texts['dev'][i]!r}"
        for i, row in enumerate(scores)
        if max(row) >= TOO_SIMILAR
    ]


def _label_problems(where: str, row: dict[str, Any]) -> list[str]:
    wrong = row["gate"] not in GATES or (row["route"] in ROUTES) != (row["gate"] == "question")
    return [f"{where}: bad gate or route"] if wrong or not set(row["also"].get("route", [])) <= ROUTES - {row["route"]} else []


def intent_problems(intents: dict[str, list[dict[str, Any]]]) -> list[str]:
    found, families, ids, texts = [], defaultdict(set), Counter(), Counter()
    for split, rows in intents.items():
        for row in rows:
            where = f"intent {row['id']}"
            ids[row["id"]] += 1
            texts[normalise(row["text"]) or row["text"]] += 1
            families[row["family"]].add(split)
            found += _label_problems(where, row)
            if row["split"] != split or not row["text"].strip():
                found.append(f"{where}: bad split or empty text")
            if row["gate"] != "question" and any(
                row[flag] for flag in ("needs_history", "comparison", "temporal", "hard_negative")
            ):
                found.append(f"{where}: flags are only labelled for questions")
    found += [f"intent {i}: duplicate id" for i, n in ids.items() if n > 1]
    found += [f"intent text appears twice: {text!r}" for text, n in texts.items() if n > 1]
    found += [f"intent family {name} is in both splits" for name, splits in families.items() if len(splits) > 1]
    return found + _near_duplicates("intents", {split: [r["text"] for r in rows] for split, rows in intents.items()})


def conversation_problems(
    conversations: dict[str, list[dict[str, Any]]], docs: dict[str, Any], texts: dict[str, str], clusters: dict[str, Any]
) -> list[str]:
    found, ids, quotes = [], Counter(), defaultdict(set)
    for split, rows in conversations.items():
        for conversation in rows:
            earlier = ""  # what the user has said so far
            for n, turn in enumerate(conversation["turns"], 1):
                where, evidence = f"turn {turn['id']}", turn["evidence"]
                ids[turn["id"]] += 1
                found += _label_problems(where, turn)
                if conversation["split"] != split or turn["id"] != f"{conversation['id']}-{n}":
                    found.append(f"{where}: bad split or id")
                for e in evidence:
                    if not e["quote"] or e["quote"] not in texts.get(e["document"], ""):
                        found.append(f"{where}: quote is not verbatim in {e['document']}")
                    elif docs[e["document"]]["access_group"] not in conversation["groups"]:
                        found.append(f"{where}: evidence is outside the reader's groups")
                    quotes[e["document"], e["quote"]].add(split)
                facts = {e["fact"] for e in evidence}
                if facts != set(range(len(facts))) or turn["answerable"] != bool(facts):
                    found.append(f"{where}: facts are not numbered from 0, or the answerable flag is wrong")
                if turn["gate"] == "question":
                    found += _question_turn_problems(where, turn, facts, clusters, first=n == 1)
                elif turn["rewrites"] or evidence or any(normalise(a[0]) not in normalise(earlier) for a in turn["answers"]):
                    found.append(
                        f"{where}: only questions have rewrites and evidence; other answers must come from the user's own words"
                    )
                earlier += " " + turn["message"]
    found += [f"turn {i}: duplicate id" for i, n in ids.items() if n > 1]
    found += [f"conversation evidence shared by dev and test in {key[0]}" for key, splits in quotes.items() if len(splits) > 1]
    rewrites = {
        split: [turn["rewrites"][0] for c in rows for turn in c["turns"] if turn["rewrites"]]
        for split, rows in conversations.items()
    }
    return found + _near_duplicates("conversations", rewrites)


def _question_turn_problems(
    where: str, turn: dict[str, Any], facts: set[int], clusters: dict[str, Any], *, first: bool
) -> list[str]:
    found: list[str] = []
    if turn["reference"] not in REFERENCES or turn["form"] not in FORMS or not turn["rewrites"]:
        found.append(f"{where}: bad reference, form, or no standalone rewrite")
    if (turn["form"] == "clarify") != turn["should_clarify"] or (turn["needs_history"] is None) != turn["should_clarify"]:
        found.append(f"{where}: clarification labels disagree")
    if first and (turn["needs_history"] or turn["carry"]):
        found.append(f"{where}: a first turn has no history")
    if turn["answerable"] != bool(turn["answers"]) or turn["answerable"] == (turn["form"] in ("unanswerable", "clarify")):
        found.append(f"{where}: answers, form and answerable flag disagree")
    wanted = {i for group in turn["carry"] for i in group}
    if not (wanted | {*turn["may_carry"], *turn["avoid"]}) <= set(clusters) or (wanted | {*turn["may_carry"]}) & {*turn["avoid"]}:
        found.append(f"{where}: unknown entity, or one that is both allowed and to be avoided")
    in_message = named_entities(turn["message"])
    for rewrite in [] if turn["should_clarify"] else turn["rewrites"]:
        names = named_entities(rewrite)
        for group in turn["carry"]:
            if not any(ids <= set(group) for ids in names):
                found.append(f"{where}: the gold rewrite does not carry {'/'.join(group)}")
            if any(ids <= set(group) for ids in in_message):
                found.append(f"{where}: {'/'.join(group)} is already named in the message")
        if new := [ids for ids in names if ids not in in_message and not ids & (wanted | {*turn["may_carry"]})]:
            found.append(f"{where}: the gold rewrite adds unlisted names {sorted(map(sorted, new))}")
    evidence = normalise(" ".join(e["quote"] for e in turn["evidence"]))
    counted = turn["count"] is not None and len(facts) > 1
    for aliases in turn["answers"]:
        if not counted and aliases[0] not in ("Yes", "No") and not any(f" {normalise(a)} " in f" {evidence} " for a in aliases):
            found.append(f"{where}: answer {aliases[0]!r} is not in its evidence")
    if turn["count"] is not None and (str(turn["count"]) not in turn["answers"][0] or (counted and turn["count"] != len(facts))):
        found.append(f"{where}: the count disagrees with the answer or the evidence")
    if bool(turn["list"]) != (turn["form"] == "list"):
        found.append(f"{where}: list questions need a gold set")
    if gold := turn["list"]:
        if {*gold["items"], *gold["optional"]} - set(clusters) or len(gold["items"]) != len(turn["answers"]):
            return [*found, f"{where}: list items are unknown or do not match the answers"]
        for item, aliases in zip(gold["items"], turn["answers"], strict=True):
            names = [normalise(name) for name in (clusters[item]["name"], *clusters[item]["aliases"])]
            if clusters[item]["type"] not in gold["types"] or not any(normalise(aliases[0]) in name for name in names):
                found.append(f"{where}: list item {item} has another type, or its answer is in another position")
    return found


def list_problems(
    row: dict[str, Any], split: str, docs: dict[str, Any], texts: dict[str, str], clusters: dict[str, Any], positive: set[tuple]
) -> list[str]:
    """`list` holds the complete set for both forms; the answers are its members, or their number for a count."""
    found, where, gold = [], f"list question {row['id']}", row["list"]
    if row["split"] != split or row["form"] not in ("list", "count") or not row["answerable"] or not gold["items"]:
        found.append(f"{where}: bad split or form, or an empty set")
    if {e["fact"] for e in row["evidence"]} != set(range(len({e["fact"] for e in row["evidence"]}))):
        found.append(f"{where}: facts are not numbered from 0")
    for e in row["evidence"]:
        if not e["quote"] or e["quote"] not in texts.get(e["document"], ""):
            found.append(f"{where}: quote is not verbatim in {e['document']}")
        elif docs[e["document"]]["access_group"] not in row["groups"]:
            found.append(f"{where}: evidence is outside the reader's groups")
    if {*gold["items"], *gold["optional"]} - set(clusters) or len({*gold["items"], *gold["optional"]}) != len(
        gold["items"] + gold["optional"]
    ):
        return [*found, f"{where}: unknown or repeated items"]
    evidence = f" {normalise(' '.join(e['quote'] for e in row['evidence']))} "
    for item in gold["items"]:
        if clusters[item]["type"] not in gold["types"]:
            found.append(f"{where}: {item} has another type")
        if not any(f" {normalise(name)} " in evidence for name in (clusters[item]["name"], *clusters[item]["aliases"])):
            found.append(f"{where}: {item} is not in the evidence")
    if row["form"] == "count":
        if row["count"] != len(gold["items"]) or str(row["count"]) not in row["answers"][0]:
            found.append(f"{where}: the count disagrees with the answer or the set")
    elif row["count"] is not None or len(row["answers"]) != len(gold["items"]):
        found.append(f"{where}: the answers do not match the set")
    else:
        for item, aliases in zip(gold["items"], row["answers"], strict=True):
            names = [normalise(name) for name in (clusters[item]["name"], *clusters[item]["aliases"])]
            if not any(normalise(aliases[0]) in name for name in names):
                found.append(f"{where}: answer {aliases[0]!r} is in another position")
    ends = {edge[key] for edge in row["path"] for key in ("source", "target")}
    for edge in row["path"]:
        if (edge["source"], edge["relation"], edge["target"] or edge["literal"], edge["polarity"]) not in positive:
            found.append(f"{where}: path edge {edge['source']} {edge['relation']} is not in relations.jsonl")
    if row["path"] and not set(gold["items"]) <= ends:
        found.append(f"{where}: the path does not reach every item")
    return found


def problems(gold: dict[str, Any]) -> list[str]:
    found: list[str] = []
    docs, clusters = gold["documents"], gold["clusters"]
    texts = {doc_id: source_text(doc["source"]) for doc_id, doc in docs.items()}
    if {doc["source"] for doc in docs.values()} != {path.name for path in sources().iterdir()}:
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
    for split, rows in gold["lists"].items():
        for row in rows:
            ids[row["id"]] += 1
            found += list_problems(row, split, docs, texts, clusters, positive)
    found += [f"question {q}: duplicate id" for q, n in ids.items() if n > 1]
    found += [f"evidence shared by dev and test in {key[0]}" for key, splits in quotes.items() if len(splits) > 1]
    found += intent_problems(gold["intents"])
    return found + conversation_problems(gold["conversations"], docs, texts, clusters)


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
        "lists": {split: Counter(row["form"] for row in rows) for split, rows in gold["lists"].items()},
        **{f"intents_{split}": _intent_statistics(rows) for split, rows in gold["intents"].items() if rows},
        **{
            f"conversations_{split}": _conversation_statistics(rows, gold)
            for split, rows in gold["conversations"].items()
            if rows
        },
    }


def _intent_statistics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    flags = ("needs_history", "comparison", "temporal", "hard_negative")
    return {
        "messages": len(rows), "families": len({r["family"] for r in rows}), "gate": dict(Counter(r["gate"] for r in rows)),
        "route": dict(Counter(r["route"] for r in rows if r["route"])), **{flag: sum(r[flag] for r in rows) for flag in flags},
        "with_an_accepted_alternative": sum(bool(r["also"]) for r in rows),
    }  # fmt: skip


def _conversation_statistics(rows: list[dict[str, Any]], gold: dict[str, Any]) -> dict[str, Any]:
    turns = [turn for row in rows for turn in row["turns"]]
    asked = [turn for turn in turns if turn["gate"] == "question"]
    used = {
        split: {(e["document"], e["quote"]) for q in questions for e in q["evidence"]}
        for split, questions in gold["questions"].items()
    }
    mine = {(e["document"], e["quote"]) for turn in turns for e in turn["evidence"]}
    return {
        "conversations": len(rows), "turns": len(turns), "questions": len(asked), "gate": dict(Counter(t["gate"] for t in turns)),
        "route": dict(Counter(t["route"] for t in asked)), "reference": dict(Counter(t["reference"] for t in asked)),
        "form": dict(Counter(t["form"] for t in asked)), "needs_history": sum(bool(t["needs_history"]) for t in asked),
        "answerable": sum(t["answerable"] for t in asked), "turns_with_entities_to_carry": sum(bool(t["carry"]) for t in asked),
        "evidence_quotes": len(mine), **{f"quotes_also_in_questions_{split}": len(mine & quotes) for split, quotes in used.items()},
    }  # fmt: skip


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, default=ROOT, help="folder with corpus/ and gold/")
    use_suite(parser.parse_args().suite)
    data = load()
    errors = problems(data)
    for name, value in statistics(data).items():
        print(f"{name}: {dict(value) if isinstance(value, dict) else value}")
    print("\n".join(errors) or "no problems")
    sys.exit(bool(errors))
