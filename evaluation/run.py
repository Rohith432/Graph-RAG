"""Run the evaluation: python -m evaluation.run {graph,retrieval,answers,lists,intents,conversations,external,ablation}
[--split dev|test] [--suite PATH]

Tune on dev only. Each run builds the corpus and a fresh index in a temporary directory and writes results.json and
report.md to <suite>/runs/<time>-<command>-<split>/; the default suite is evaluation/ itself. Files hold question ids and numbers, never document text.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from . import build_corpus, external, validate_gold
from .adapter import System
from .conversations import run_conversations
from .corpus_text import ROOT, documents, file_hash, gold_file, gold_rows, sources, suite, use_suite
from .intents import LABELS, run_intents
from .lists import run_lists
from .scoring import (
    ALL_GROUPS,
    Evidence,
    average,
    compare,
    latency,
    leaks,
    score_answer,
    score_graph,
    score_path,
    score_retrieval,
)  # fmt: skip

BASELINE = "hybrid"
CHALLENGERS = ["local", "multi_hop", "auto"]
MODES = ["keyword", "vector", BASELINE, *CHALLENGERS, "global"]
RETRIEVAL_HEADLINE, ANSWER_HEADLINE = "recall@5", "containment"  # fixed in advance; other comparisons are secondary
DAMPING = [0.3, 0.5, 0.7, 0.85]
Result = dict[str, Any]


# ---------- run description ----------
def _memory_gb() -> float | None:
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (ValueError, OSError, AttributeError):
        return None


def _cpu() -> str:
    try:
        lines = Path("/proc/cpuinfo").read_text().splitlines()
        return next(line.split(":", 1)[1].strip() for line in lines if line.startswith("model name"))
    except (OSError, StopIteration):
        return platform.processor() or "unknown"


def _git(*args: str) -> str | None:
    done = subprocess.run(["git", "-C", str(ROOT.parent), *args], capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def describe(args: argparse.Namespace) -> Result:
    return {
        "command": args.command, "suite": suite().name, "split": args.split, "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "HEAD"), "uncommitted_changes": bool(_git("status", "--porcelain")),
        "hardware": {"cpu": _cpu(), "cpus": os.cpu_count(), "memory_gb": _memory_gb(), "system": platform.platform()},
        "software": {"python": platform.python_version(), **{p: version(p) for p in ("numpy", "spacy", "onnxruntime", "networkx")}},
        "dataset": {
            "sources_sha256": file_hash(*sources().iterdir(), suite() / "corpus" / "documents.jsonl"),
            "graph_gold_sha256": file_hash(*map(gold_file, ("entities", "clusters", "relations"))),
            **{
                f"{name}_sha256": {
                    s: file_hash(path) for s in validate_gold.SPLITS if (path := gold_file(f"{name}_{s}")).exists()
                }
                for name in ("questions", "lists", "intents", "conversations")
            },
        },
    }  # fmt: skip


# ---------- shared steps ----------
EXTRACTION = "offline"  # or the name of a folder in evaluation/recordings (--extraction)


def corpus_system(work: Path, name: str, **overrides: Any) -> tuple[System, float]:
    """A fresh index of the whole corpus."""
    paths = build_corpus.build(work / "corpus")
    if EXTRACTION == "offline":
        system = System(work / name, overrides)
    else:
        from . import recorded

        system = System(work / name, overrides, build=recorded.build_with(EXTRACTION))
    return system, system.ingest(paths, {doc_id: doc["access_group"] for doc_id, doc in documents().items()})


def load_questions(split: str) -> list[Result]:
    return gold_rows(f"questions_{split}")


def cluster_names() -> dict[str, list[str]]:
    return {row["id"]: [row["name"], *row["aliases"]] for row in gold_rows("clusters")}


def by_type(questions: list[Result], rows: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    groups = defaultdict(list)
    for q in questions:
        if q["id"] in rows:
            groups[q["type"]].append(rows[q["id"]])
    return {kind: {"questions": len(group), **average(group)} for kind, group in groups.items()}


def run_retrieval(system: System, questions: list[Result], modes: list[str]) -> Result:
    evidence, names = Evidence(system, questions), cluster_names()
    scores: dict[str, dict] = {mode: {} for mode in modes}
    out: Result = {"unmapped_evidence": evidence.unmapped, "modes": {}}
    for mode in modes:
        times, legs, used, leaked = [], Counter(), Counter(), 0
        for q in questions:
            reply = system.retrieve(q["question"], q["groups"], mode)
            times.append(reply.ms)
            used[reply.retrieval.mode] += 1
            legs.update({leg for item in reply.retrieval.chunks for leg in item.sources})
            leaked += leaks(q, reply, system)
            if q["answerable"]:
                scores[mode][q["id"]] = score_retrieval(q, reply, evidence)
                if q["path"] and len(q["path"]) > 1:
                    scores[mode][q["id"]] |= score_path(q, reply, names)
        out["modes"][mode] = {
            "questions": len(scores[mode]), "mean": average(list(scores[mode].values())), "by_type": by_type(questions, scores[mode]),
            "latency": latency(times), "access_leaks": leaked, "modes_used": dict(used), "questions_per_leg": dict(legs),
        }  # fmt: skip
    return out | _compared(scores, modes, [RETRIEVAL_HEADLINE, "ndcg@10", "all_evidence@5"]) | {"per_question": scores}


def _compared(scores: dict[str, dict], modes: list[str], metrics: list[str]) -> Result:
    challengers = [mode for mode in CHALLENGERS if mode in modes]
    if BASELINE not in modes or not challengers or not scores[BASELINE]:
        return {"comparisons": {}}
    return {"comparisons": {metric: compare(scores, BASELINE, challengers, metric) for metric in metrics}}


def run_answers(system: System, questions: list[Result], modes: list[str]) -> Result:
    from . import metrics

    evidence = Evidence(system, questions)
    scores: dict[str, dict] = {mode: {} for mode in modes}
    out: Result = {"unmapped_evidence": evidence.unmapped, "modes": {}}
    for mode in modes:
        times, leaked = [], 0
        for q in questions:
            reply = system.ask(q["question"], q["groups"], mode)
            times.append(reply.ms)
            leaked += leaks(q, reply, system)
            scores[mode][q["id"]] = score_answer(q, reply, system, evidence)
        answerable = {q["id"]: scores[mode][q["id"]] for q in questions if q["answerable"]}
        abstained = [bool(scores[mode][q["id"]]["abstained"]) for q in questions]
        out["modes"][mode] = {
            "questions": len(questions), "answerable": len(answerable), "mean": average(list(answerable.values())),
            "abstention": metrics.abstention(abstained, [q["answerable"] for q in questions]),
            "by_type": by_type(questions, scores[mode]), "latency": latency(times), "access_leaks": leaked,
        }  # fmt: skip
    return out | _compared(scores, modes, [ANSWER_HEADLINE, "evidence_coverage"]) | {"per_question": scores}


# ---------- commands ----------
def graph_command(args: argparse.Namespace, work: Path) -> Result:
    system, seconds = corpus_system(work, "app")
    return system.describe() | {"ingest_seconds": seconds, "graph": score_graph(system, args.split)}


def retrieval_command(args: argparse.Namespace, work: Path) -> Result:
    system, seconds = corpus_system(work, "app")
    return system.describe() | {
        "ingest_seconds": seconds,
        "retrieval": run_retrieval(system, load_questions(args.split), args.modes),
    }


def answers_command(args: argparse.Namespace, work: Path) -> Result:
    system, seconds = corpus_system(work, "app")
    return system.describe() | {"ingest_seconds": seconds, "answers": run_answers(system, load_questions(args.split), args.modes)}


def lists_command(args: argparse.Namespace, work: Path) -> Result:
    system, seconds = corpus_system(work, "app")
    return system.describe() | {"ingest_seconds": seconds, "lists": run_lists(system, gold_rows(f"lists_{args.split}"))}


def intents_command(args: argparse.Namespace, work: Path) -> Result:
    system = System(work / "app")  # nothing is indexed: the classifier sees the message only
    return system.describe() | {"intents": run_intents(system, gold_rows(f"intents_{args.split}"))}


def conversations_command(args: argparse.Namespace, work: Path) -> Result:
    system, seconds = corpus_system(work, "app")
    rows = gold_rows(f"conversations_{args.split}")
    return system.describe() | {"ingest_seconds": seconds, "conversations": run_conversations(system, rows)}


def external_command(args: argparse.Namespace, work: Path) -> Result:
    """HotpotQA and MuSiQue. 'dev' and 'test' use different seeds, so that tuning never sees the test sample."""
    out: Result = {"datasets": {}}
    modes = [mode for mode in args.modes if mode != "global"]
    for name in args.datasets:
        held_out = external.load(name, args.questions, args.seed)
        data = held_out
        if args.split == "dev":
            taken = {q["id"] for q in held_out["questions"]}
            rows = [r for r in json.loads(external.download(name).read_bytes()) if str(r.get("_id") or r["id"]) not in taken]
            data = {**held_out, **external.subset(name, rows, args.questions, args.seed + 1)}
        system = System(work / name)
        seconds = system.ingest(external.write_corpus(data, work / f"{name}-files"), {})
        out |= system.describe()
        out["datasets"][name] = {
            **{key: data[key] for key in ("licence", "source", "sha256", "seed")}, "questions": len(data["questions"]),
            "passages": len(data["corpus"]), "ingest_seconds": seconds,
            "retrieval": run_retrieval(system, data["questions"], modes), "answers": run_answers(system, data["questions"], modes),
        }  # fmt: skip
    return out


def ablation_command(args: argparse.Namespace, work: Path) -> Result:
    questions = load_questions(args.split)
    system, seconds = corpus_system(work, "app")
    out = system.describe() | {"ingest_seconds": seconds, "ablations": {}}
    for name in args.only or ABLATIONS:
        out["ablations"][name] = ABLATIONS[name](system, questions, args.split, work)
    return out


# ---------- ablations ----------
def _headline(result: Result, modes: list[str]) -> dict[str, dict[str, float]]:
    keep = ("recall@5", "recall@10", "ndcg@10", "mrr@10", "all_evidence@5")
    return {
        mode: {name: result["modes"][mode]["mean"][name] for name in keep} | result["modes"][mode]["latency"] for mode in modes
    }


def graph_leg(system: System, questions: list[Result], split: str, work: Path) -> Result:
    """Same lexical and dense legs, with and without the graph: each challenger mode against 'hybrid'."""
    result = run_retrieval(system, questions, [BASELINE, *CHALLENGERS])
    return {"variants": _headline(result, [BASELINE, *CHALLENGERS]), "comparisons": result["comparisons"]}


def damping(system: System, questions: list[Result], split: str, work: Path) -> Result:
    return {"variants": {
        f"ppr_damping={value}": _headline(run_retrieval(system.with_settings(ppr_damping=value), questions, ["local"]), ["local"])["local"]
        for value in DAMPING
    }}  # fmt: skip


def embedder(system: System, questions: list[Result], split: str, work: Path) -> Result:
    variants = {}
    for name in ("minilm", "hashing"):
        other, seconds = corpus_system(work, f"embedder-{name}", embedder=name)
        result = run_retrieval(other, questions, ["vector", BASELINE, "auto"])
        for mode, row in _headline(result, ["vector", BASELINE, "auto"]).items():
            variants[f"{name} / {mode}"] = row | {"ingest_seconds": seconds}
    return {"variants": variants}


def resolution(system: System, questions: list[Result], split: str, work: Path) -> Result:
    """The application's rules against merging identical names only, over the same extracted mentions."""
    scores = score_graph(system, split)["resolution"]
    return {"variants": {
        label: {f"{metric}_{part}": value for metric, row in scores[key].items() for part, value in row.items()}
        for label, key in (("rules", "system"), ("exact names", "exact_name_baseline"))
    }}  # fmt: skip


def communities(system: System, questions: list[Result], split: str, work: Path) -> Result:
    """Leiden and Louvain on the same projected relationship graph, five seeds each; quality is modularity."""
    import networkx as nx
    from graspologic_native import leiden

    graph = nx.Graph()
    for a in system.assertions(ALL_GROUPS):
        if a.object_id and a.polarity == "positive" and a.object_id != a.subject_id:
            weight = graph.get_edge_data(a.subject_id, a.object_id, {"weight": 0.0})["weight"]
            graph.add_edge(a.subject_id, a.object_id, weight=weight + 1.0)
    edges = [(u, v, d["weight"]) for u, v, d in graph.edges(data=True)]
    if not edges:
        return {"skipped": "the graph has no relationships"}

    def by_leiden(seed: int) -> list[set]:
        parts = defaultdict(set)
        for node, part in leiden(edges=edges, resolution=1.0, randomness=0.001, iterations=2, use_modularity=True, seed=seed)[
            1
        ].items():
            parts[part].add(node)
        return list(parts.values())

    variants = {}
    runs = {"leiden": by_leiden, "louvain": lambda seed: nx.community.louvain_communities(graph, seed=seed)}
    for name, run in runs.items():
        rows = []
        for seed in range(1, 6):
            start = time.perf_counter()
            parts = run(seed)
            ms = (time.perf_counter() - start) * 1000
            broken = sum(not nx.is_connected(graph.subgraph(part)) for part in parts)
            rows.append(
                {"modularity": nx.community.modularity(graph, parts), "communities": len(parts), "disconnected": broken, "ms": ms}
            )
        variants[name] = average(rows)
    return {"nodes": len(graph), "edges": len(edges), "variants": variants}


def caching(system: System, questions: list[Result], split: str, work: Path) -> Result:
    """Ingestion with the cache off, cold and warm; then each question asked twice with the cache on."""
    variants: Result = {}
    _, off = corpus_system(work, "cache-off", cache_enabled=False)
    cold_system, cold = corpus_system(work, "cache-cold")
    warm_dir = work / "cache-warm"
    warm_dir.mkdir()
    for path in cold_system.data_dir.glob("cache.db*"):
        shutil.copyfile(path, warm_dir / path.name)
    _, warm = corpus_system(work, "cache-warm")
    for name, seconds in (("ingest, cache off", off), ("ingest, cold cache", cold), ("ingest, warm cache", warm)):
        variants[name] = {"seconds": seconds}
    times, replies, hits = defaultdict(list), defaultdict(list), 0
    for label, use_cache in (("off", False), ("first", True), ("second", True)):
        for q in questions:
            reply = cold_system.ask(q["question"], q["groups"], "auto", use_cache)
            times[label].append(reply.ms)
            replies[label].append((reply.answer.text, [c.chunk_id for c in reply.answer.citations]))
            hits += label == "second" and reply.answer_cache_hit
    for label, values in times.items():
        variants[f"query, {label}"] = latency(values)
    return {"variants": variants, "answer_cache_hits_on_second_pass": hits, "questions": len(questions),
            "answers_identical_with_and_without_cache": replies["off"] == replies["first"] == replies["second"]}  # fmt: skip


def context_order(system: System, questions: list[Result], split: str, work: Path) -> Result:
    """The same retrieved chunks handed to the generator in a different order."""

    def document_order(items: list) -> list:
        return sorted(items, key=lambda item: (item.chunk.document_id, item.chunk.ordinal))

    def shuffled(items: list) -> list:
        return random.Random(0).sample(items, len(items))

    orders: dict[str, Callable] = {
        "ranked": list,
        "reversed": lambda i: i[::-1],
        "document": document_order,
        "shuffled": shuffled,
    }
    evidence, variants, scores = Evidence(system, questions), {}, defaultdict(dict)
    for q in questions:
        reply = system.retrieve(q["question"], q["groups"], "auto")
        original = reply.retrieval
        for name, order in orders.items():
            reply.retrieval = original.model_copy(update={"chunks": order(original.chunks)})
            reply.answer = system.generate(reply.retrieval, q["groups"])
            scores[name][q["id"]] = score_answer(q, reply, system, evidence)
    for name, rows in scores.items():
        variants[name] = average([rows[q["id"]] for q in questions if q["answerable"]])
    challengers = [name for name in orders if name != "ranked"]
    return {"variants": variants, "comparisons": {ANSWER_HEADLINE: compare(scores, "ranked", challengers, ANSWER_HEADLINE)}}


ABLATIONS: dict[str, Callable[[System, list[Result], str, Path], Result]] = {
    "graph_leg": graph_leg, "ppr_damping": damping, "resolution": resolution, "communities": communities,
    "embedder": embedder, "cache": caching, "context_order": context_order,
}  # fmt: skip


# ---------- report ----------
def _cell(value: Any) -> str:
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def _table(rows: dict[str, dict[str, Any]], first: str, columns: list[str] | None = None) -> Iterator[str]:
    columns = columns or list(dict.fromkeys(key for row in rows.values() for key in row))
    yield f"| {first} | " + " | ".join(columns) + " |"
    yield "|---" * (len(columns) + 1) + "|"
    for name, row in rows.items():
        yield f"| {name} | " + " | ".join(_cell(row[c]) if c in row else "-" for c in columns) + " |"
    yield ""


def _comparison_lines(comparisons: Result, baseline: str) -> Iterator[str]:
    for position, (metric, rows) in enumerate(comparisons.items()):
        yield f"**{metric}, difference from {baseline}** ({'headline' if position == 0 else 'secondary'}; 95% paired bootstrap " \
              "interval, sign-flip p, Holm-adjusted)"  # fmt: skip
        yield ""
        yield from _table(rows, "system", ["n", "difference", "low", "high", "p", "p_holm"])


def _question_lines(result: Result, columns: list[str]) -> Iterator[str]:
    if result["unmapped_evidence"]:
        yield f"Gold facts found in no indexed chunk (they count as misses): {', '.join(result['unmapped_evidence'])}."
        yield ""
    yield from _comparison_lines(result["comparisons"], BASELINE)
    flat = {
        mode: {**row["mean"], **row.get("abstention", {}), **row["latency"], "access_leaks": row["access_leaks"]}
        for mode, row in result["modes"].items()
    }
    shown = [c for c in columns if any(c in row for row in flat.values())]
    yield from _table(flat, "mode", [*shown, "p50_ms", "p95_ms", "access_leaks"])
    key = columns[0]
    kinds = dict.fromkeys(kind for row in result["modes"].values() for kind in row["by_type"])
    yield f"{key} by question type (small groups: descriptive only)"
    yield ""
    yield from _table({
        kind: {"questions": next(iter(result["modes"].values()))["by_type"][kind]["questions"]}
        | {mode: row["by_type"][kind][key] for mode, row in result["modes"].items() if key in row["by_type"][kind]} for kind in kinds
    }, "type")  # fmt: skip


RETRIEVAL_COLUMNS = [
    "recall@5",
    "recall@10",
    "precision@5",
    "hit@5",
    "mrr@10",
    "ndcg@10",
    "all_evidence@5",
    "all_evidence@10",
    "path_f1",
    "path_exact",
]
ANSWER_COLUMNS = ["containment", "exact_match", "token_f1", "citation_validity", "citation_precision", "citation_recall",
                  "evidence_coverage", "answer_words", "precision", "recall", "false_abstain_rate"]  # fmt: skip
ANSWER_NOTE = ("`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for "
               "correctness. `citation_validity` is an integrity check.")  # fmt: skip


LABEL_COLUMNS = ["messages", "macro_f1", "low", "high", "macro_f1_accepting_alternatives", "accuracy", "majority_class",
                 "majority_macro_f1", "majority_accuracy"]  # fmt: skip


def _label_lines(labels: Result) -> Iterator[str]:
    yield "Macro F1 with a 95% bootstrap interval over paraphrase families or conversations"
    yield ""
    yield from _table(labels, "label", LABEL_COLUMNS)
    gains = {name: row["gain_over_majority"] for name, row in labels.items()}
    yield "Macro F1, difference from the majority class (paired bootstrap)"
    yield ""
    yield from _table(gains, "label")
    for name, row in labels.items():
        yield f"### {name}"
        yield ""
        yield from _table(row["per_class"], "class")
        columns = sorted({p for found in row["confusion"].values() for p in found})
        yield "Rows: gold. Columns: predicted."
        yield ""
        yield from _table({g: {p: found.get(p, 0) for p in columns} for g, found in row["confusion"].items()}, "gold")


def _list_lines(result: Result) -> Iterator[str]:
    yield "## Lists and counts"
    yield ""
    yield "Item scores are pooled over the questions. Intervals are 95% bootstrap intervals over questions."
    yield ""
    yield from _table({"lists": result["lists"]}, "form")
    yield from _table({"counts": result["counts"]}, "form")
    yield from _table({"all": result["latency"] | {"access_leaks": result["access_leaks"]}}, "questions")


def _intent_lines(result: Result) -> Iterator[str]:
    yield "## Intents"
    yield ""
    yield from _label_lines({name: result["labels"][name] for name in LABELS})
    yield "### Questions that reach the search"
    yield ""
    yield from _table(result["questions_reaching_search"], "group")
    yield from _table({"classifier": result["latency"] | result["decided_by"]}, "latency and deciding step")


def _conversation_lines(result: Result) -> Iterator[str]:
    yield "## Conversations"
    yield ""
    yield f"{result['conversations']} conversations, {result['turns']} turns, {result['scored_questions']} scored questions. {ANSWER_NOTE}"
    yield ""
    if result["unmapped_evidence"]:
        yield f"Gold facts found in no indexed chunk (they count as misses): {', '.join(result['unmapped_evidence'])}."
        yield ""
    for subset, metrics in result["comparisons"].items():
        for metric, rows in metrics.items():
            headline = subset == "turns that need history"
            yield f"**{metric}, {subset}, difference from raw** ({'headline' if headline else 'secondary'}; 95% paired bootstrap interval " \
                  "over conversations, sign-flip p, Holm-adjusted)"  # fmt: skip
            yield ""
            yield from _table(rows, "question text", ["n", "difference", "low", "high", "p", "p_holm"])
    yield from _table(result["systems"], "question text")
    for key in ("by_reference", "by_form"):
        for metric in ("recall@5", "containment"):
            yield f"{metric} {key.replace('_', ' ')} (small groups: descriptive only)"
            yield ""
            yield from _table({
                kind: {"turns": row["turns"]} | {name: cells[metric] for name, cells in row.items() if name != "turns" and metric in cells}
                for kind, row in result[key].items()
            }, key.removeprefix("by_"))  # fmt: skip
    rewriting = result["rewriting"]
    yield "### Rewriting"
    yield ""
    yield from _table(rewriting["carried_entities"], "carried entities")
    yield from _table({k: {"value": v} for k, v in rewriting.items() if not isinstance(v, dict)}, "measure")
    yield "### Clarifying questions"
    yield ""
    yield from _table({"application": result["clarification"]}, "system")
    yield "### Isolation (every row except the first and the refusals should be 0)"
    yield ""
    yield from _table({k: {"value": v} for k, v in result["isolation"].items()}, "check")
    understanding = result["understanding"]
    yield "### Intents inside conversations"
    yield ""
    yield from _label_lines({k: v for k, v in understanding.items() if isinstance(v, dict)})
    yield from _table({k: {"value": v} for k, v in understanding.items() if not isinstance(v, dict)}, "measure")


def report(results: Result) -> str:
    run = results["run"]
    lines = [
        f"# Evaluation: {run['command']}, suite {run['suite']}, {run['split']} split", "",
        f"- Started {run['started']}, took {results['total_seconds']:.0f} s",
        f"- Commit `{run['commit']}`{' with uncommitted changes' if run['uncommitted_changes'] else ''}",
        f"- Hardware: {run['hardware']['cpu']}, {run['hardware']['cpus']} CPUs, {run['hardware']['memory_gb']} GB, {run['hardware']['system']}",
        f"- Software: {', '.join(f'{k} {v}' for k, v in run['software'].items())}",
        f"- Generator `{results.get('generator')}`, embedder `{results.get('embedder')}`",
        f"- Settings: {json.dumps(results.get('settings'))}",
        f"- Dataset SHA-256: {json.dumps(run['dataset'])}", "",
    ]  # fmt: skip
    if "ingest_seconds" in results:
        lines += [f"Indexing the corpus took {results['ingest_seconds']:.1f} s.", ""]
    if graph := results.get("graph"):
        lines += ["## Graph quality", "", *_table(graph["extraction"], "measure"), "## Entity resolution", ""]
        pairs = {
            f"{who}, {measure}": row
            for who in ("system", "exact_name_baseline")
            for measure, row in graph["resolution"][who].items()
        }
        lines += [*_table(pairs, "clustering"), "## Other", ""]
        single = {k: v for k, v in graph.items() if not isinstance(v, dict)}
        single |= (
            {k: v for k, v in graph["resolution"].items() if not isinstance(v, dict)} | graph["traps"] | graph["whole_graph"]
        )
        lines += _table({k: {"value": v} for k, v in single.items()}, "measure")
    if "retrieval" in results:
        lines += ["## Retrieval", "", *_question_lines(results["retrieval"], RETRIEVAL_COLUMNS)]
    if "answers" in results:
        lines += ["## Answers", "", ANSWER_NOTE, "", *_question_lines(results["answers"], ANSWER_COLUMNS)]
    if "lists" in results:
        lines += _list_lines(results["lists"])
    if "intents" in results:
        lines += _intent_lines(results["intents"])
    if "conversations" in results:
        lines += _conversation_lines(results["conversations"])
    for name, data in results.get("datasets", {}).items():
        lines += [f"## {name}", "", f"{data['questions']} questions, {data['passages']} passages, seed {data['seed']}, {data['licence']}, "
                  f"indexed in {data['ingest_seconds']:.1f} s. File SHA-256 `{data['sha256']}`.", ""]  # fmt: skip
        lines += ["### Retrieval", "", *_question_lines(data["retrieval"], RETRIEVAL_COLUMNS)]
        lines += ["### Answers", "", ANSWER_NOTE, "", *_question_lines(data["answers"], ANSWER_COLUMNS)]
    for name, data in results.get("ablations", {}).items():
        lines += [f"## Ablation: {name}", "", " ".join((ABLATIONS[name].__doc__ or "").split()), ""]
        lines += (
            [*_table({k: {"value": v} for k, v in data.items() if not isinstance(v, dict)}, "measure")]
            if set(data) - {"variants", "comparisons"}
            else []
        )
        lines += [*_table(data.get("variants", {}), "variant")] if data.get("variants") else []
        lines += _comparison_lines(data.get("comparisons", {}), "ranked" if name == "context_order" else BASELINE)
    return "\n".join(lines).rstrip() + "\n"


COMMANDS = {"graph": graph_command, "retrieval": retrieval_command, "answers": answers_command, "lists": lists_command,
            "intents": intents_command, "conversations": conversations_command, "external": external_command, "ablation": ablation_command}  # fmt: skip


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        command = commands.add_parser(name)
        command.add_argument("--split", choices=["dev", "test"], default="dev")
        command.add_argument("--suite", type=Path, default=ROOT, help="folder with corpus/ and gold/")
        command.add_argument("--out", type=Path, help="default: runs/ in the suite")
        command.add_argument("--extraction", default="offline", help="offline, or a folder in evaluation/recordings")
        if name in ("retrieval", "answers", "external"):
            command.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
        if name == "external":
            command.add_argument("--datasets", nargs="+", choices=list(external.LICENCES), default=list(external.LICENCES))
            command.add_argument("--questions", type=int, default=25)
            command.add_argument("--seed", type=int, default=13)
        if name == "ablation":
            command.add_argument("--only", nargs="+", choices=list(ABLATIONS))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> Path:
    global EXTRACTION
    args = arguments(argv)
    EXTRACTION = args.extraction
    use_suite(args.suite)
    if found := validate_gold.problems(validate_gold.load()):
        sys.exit("The gold files are invalid:\n" + "\n".join(found))
    rows = {"graph": "relations", "ablation": f"questions_{args.split}", "retrieval": f"questions_{args.split}",
            "answers": f"questions_{args.split}"}.get(args.command, f"{args.command}_{args.split}")  # fmt: skip
    if args.command != "external" and not gold_rows(rows):
        sys.exit(f"This suite has no {rows}.jsonl")
    start, run = time.perf_counter(), describe(args)
    with tempfile.TemporaryDirectory(prefix="graphrag-eval-") as work:
        results = {"run": run, **COMMANDS[args.command](args, Path(work))}
    results["total_seconds"] = time.perf_counter() - start
    out = (args.out or suite() / "runs") / f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{args.command}-{args.split}-{args.extraction}"
    out.mkdir(parents=True)
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    (out / "report.md").write_text(report(results))
    print(out / "report.md")
    return out


if __name__ == "__main__":
    main()
