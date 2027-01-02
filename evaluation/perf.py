"""Speed, memory and size on this computer: python -m evaluation.perf [--sizes 24 250 1000]

24 documents are the evaluation corpus in all its file formats, asked the dev questions. Larger corpora are text files with one
paragraph each: the first N passages of the public HotpotQA and MuSiQue samples (evaluation.external, 100 questions each, seed
101, alternating), asked questions of the same samples. Each size runs in a process of its own, so that peak memory is its own.

cold = the first time a question is asked, with the models and the graph in memory. warm = the same question once more.
Writes evaluation/runs/perf.json and perf.md.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from itertools import chain, zip_longest
from pathlib import Path
from typing import Any, get_args

import numpy as np

from . import external
from .adapter import System
from .build_corpus import build
from .corpus_text import GOLD, ROOT, documents, read_jsonl

SEED = 101
SAMPLES = 100  # questions taken from each public sample; gives 2782 passages
QUESTIONS = 20
GROUPS = ["default", "restricted"]
MB = 1024 * 1024


def corpus(size: int, out: Path) -> tuple[list[Path], list[str]]:
    if size <= 24:
        paths = list(build(out).values())[:size]
        return paths, [q["question"] for q in read_jsonl(GOLD / "questions_dev.jsonl")][:QUESTIONS]
    sets = [external.load(name, SAMPLES, SEED) for name in external.LICENCES]
    mixed = [p for p in chain.from_iterable(zip_longest(*(s["corpus"] for s in sets))) if p]
    passages = list({p["id"]: p for p in mixed}.values())[:size]
    if len(passages) < size:
        raise ValueError(f"only {len(passages)} passages are available")
    questions = [q["question"] for pair in zip(*(s["questions"] for s in sets), strict=True) for q in pair]
    return list(external.write_corpus({"corpus": passages}, out).values()), questions[:QUESTIONS]


def percentiles(ms: list[float]) -> dict[str, float]:
    return {"p50": round(float(np.percentile(ms, 50)), 1), "p95": round(float(np.percentile(ms, 95)), 1)}


def timed(work) -> float:
    start = time.perf_counter()
    work()
    return (time.perf_counter() - start) * 1000


def ingest(system: System, paths: list[Path], groups: dict[str, str]) -> dict[str, Any]:
    stages: Counter[str] = Counter()
    each, graph, hits, chunks = [], [], Counter(), 0
    for path in paths:
        start = time.perf_counter()
        job = system.app.pipeline.ingest_path(path, access_group=groups.get(path.name, "default"), more_to_come=len(paths) > 1)
        each.append((time.perf_counter() - start) * 1000)
        if job.status not in ("done", "skipped"):
            raise RuntimeError(f"ingestion ended as {job.status}: {job.error}")
        stages.update(job.detail["timings_ms"])
        hits.update(job.detail["cache_hits"])
        graph.append(job.detail["timings_ms"].get("graph", 0.0))
        chunks += job.detail["counts"].get("chunks", 0)
    start = time.perf_counter()
    system.app.pipeline.settle_graph()
    settle = (time.perf_counter() - start) * 1000
    stages["graph"] += settle
    seconds = (sum(each) + settle) / 1000
    stages["other"] = seconds * 1000 - sum(stages.values())  # job records, cache cleanup, log checkpoints
    return {
        "seconds": round(seconds, 2),
        "documents_per_second": round(len(paths) / seconds, 2),
        "chunks_per_second": round(chunks / seconds, 2),
        "stage_seconds": {k: round(v / 1000, 2) for k, v in stages.items()},
        "document_ms": percentiles(each),
        "last_documents_ms": percentiles(each[-10:]),
        "last_graph_ms": percentiles(graph[-10:]),
        "cache_hit_rate": {k: round(v / (len(paths) if k == "parse" else chunks), 3) for k, v in hits.items()},
    }


def measure(size: int, work: Path) -> dict[str, Any]:
    from graphrag.models import Mode
    from graphrag.nlp import parse

    paths, questions = corpus(size, work / "files")
    groups = {d["file"]: d["access_group"] for d in documents().values()}
    system = System(work / "data")
    app = system.app
    loading = timed(lambda: (parse("Warm up."), app.embedder.embed(["Warm up."])))
    out: dict[str, Any] = {"documents": size, "model_loading_ms": round(loading), "full_index": ingest(system, paths, groups)}
    with app.db.connect() as con:
        for table in ("chunks", "entities", "assertions"):
            out[table] = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    out["peak_memory_mb"] = {"after_indexing": peak()}
    out["graph_rebuild_ms"] = percentiles([timed(app.pipeline.rebuild) for _ in range(3)])["p50"]

    # Questions. Each mode starts with an empty cache, and one other question fills what is kept in memory.
    shutil.copy(app.settings.cache_path, work / "cache.db")
    app.pipeline.rebuild()  # moves the index version, so the next question has to load the graph again
    out["first_question_after_a_change_ms"] = round(system.ask(questions[0], GROUPS, "auto", use_cache=True).ms, 1)
    out["query_ms"] = {}
    for mode in get_args(Mode):
        app.cache.clear()
        system.ask("What changed during the last year?", GROUPS, mode, use_cache=True)
        cold, warm = ([system.ask(q, GROUPS, mode, use_cache=True) for q in questions] for _ in range(2))
        if any(r.answer_cache_hit for r in cold) or not all(r.answer_cache_hit for r in warm):
            raise RuntimeError("the cold and warm runs are not what they claim to be")
        out["query_ms"][mode] = {"cold": percentiles([r.ms for r in cold]), "warm": percentiles([r.ms for r in warm])}
    out["peak_memory_mb"]["after_questions"] = peak()

    # The same files once more with the cache of the first run: what a rebuilt index costs when nothing is computed.
    (work / "again").mkdir()
    shutil.copy(work / "cache.db", work / "again" / "cache.db")
    again = System(work / "again")
    out["full_index_from_cache"] = ingest(again, paths, groups)
    # One sentence added to one document in the middle of the corpus.
    text = [p for p in paths if p.suffix in (".txt", ".md")]
    changed = text[len(text) // 2]
    changed.write_text(
        changed.read_text(encoding="utf-8") + "\n\nIt was last reviewed by Orla Winterbourne in Aberdeen.\n", encoding="utf-8"
    )
    update = ingest(again, [changed], groups)
    out["incremental_update_ms"] = round(update["seconds"] * 1000)
    out["incremental_update_stage_seconds"] = update["stage_seconds"]
    out["full_index_over_incremental"] = round(out["full_index"]["seconds"] * 1000 / out["incremental_update_ms"], 1)
    settings = again.app.settings
    out["size_mb"] = {"database": size_mb(settings.db_path), "cache": size_mb(settings.cache_path),
                      "source_files": round(sum(p.stat().st_size for p in paths) / MB, 2)}  # fmt: skip
    return out


def peak() -> int:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)


def size_mb(path: Path) -> float:
    return round(path.stat().st_size / MB, 2)


def table(results: list[dict[str, Any]]) -> str:
    def stage(r: dict[str, Any]) -> str:
        stages = Counter(r["full_index"]["stage_seconds"]).most_common(3)
        return ", ".join(f"{name} {seconds:.1f}" for name, seconds in stages)

    rows: dict[str, Any] = {
        "Passages / entities / relationships": lambda r: f"{r['chunks']} / {r['entities']} / {r['assertions']}",
        "Full index, s": lambda r: r["full_index"]["seconds"],
        "Documents per second": lambda r: r["full_index"]["documents_per_second"],
        "Slowest stages, s": stage,
        "Full index from cache, s": lambda r: r["full_index_from_cache"]["seconds"],
        "Graph rebuild, ms": lambda r: r["graph_rebuild_ms"],
        "Update one document, ms": lambda r: r["incremental_update_ms"],
        "First question after a change, ms": lambda r: r["first_question_after_a_change_ms"],
        "Peak memory, MB": lambda r: r["peak_memory_mb"]["after_questions"],
        "Database / cache, MB": lambda r: f"{r['size_mb']['database']} / {r['size_mb']['cache']}",
    }
    lines = ["| Documents | " + " | ".join(str(r["documents"]) for r in results) + " |", "|---|" + "---|" * len(results)]
    lines += [f"| {name} | " + " | ".join(str(value(r)) for r in results) + " |" for name, value in rows.items()]
    lines += ["", "Question time in ms, p50 / p95:", "", "| Mode | " + " | ".join(
        f"{r['documents']} cold | {r['documents']} warm" for r in results) + " |", "|---|" + "---|---|" * len(results)]  # fmt: skip
    for mode in results[0]["query_ms"]:
        cells = [f"{r['query_ms'][mode][k]['p50']} / {r['query_ms'][mode][k]['p95']}" for r in results for k in ("cold", "warm")]
        lines.append(f"| {mode} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sizes", type=int, nargs="+", default=[24, 250, 1000])
    parser.add_argument("--out", type=Path, default=ROOT / "runs", help="directory of perf.json and perf.md")
    parser.add_argument("--one", type=int, help=argparse.SUPPRESS)  # internal: measure one size and print JSON
    args = parser.parse_args()
    if args.one:
        with tempfile.TemporaryDirectory(prefix="graphrag-perf-") as work:
            print(json.dumps(measure(args.one, Path(work))))
        return
    results = []
    for size in args.sizes:
        command = [sys.executable, "-m", "evaluation.perf", "--one", str(size)]
        run = subprocess.run(command, cwd=ROOT.parent, stdout=subprocess.PIPE, text=True, check=True)
        results.append(json.loads(run.stdout.splitlines()[-1]))
        print(f"{size} documents: {results[-1]['full_index']['seconds']} s to index")
    machine = {"cpus": os.cpu_count(), "platform": platform.platform(), "python": platform.python_version()}
    method = {"seed": SEED, "questions": QUESTIONS, "corpus": " ".join((__doc__ or "").split("\n\n")[1].split())}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "perf.json").write_text(json.dumps({"machine": machine, "method": method, "results": results}, indent=1) + "\n")
    (args.out / "perf.md").write_text(table(results))
    print(table(results))


if __name__ == "__main__":
    main()
