"""Public multi-hop benchmarks: python -m evaluation.external [hotpotqa musique] [--questions 25] [--seed 13]

Downloads the samples published with HippoRAG and builds a small seeded subset. Nothing downloaded is committed
(evaluation/external/ is ignored by git).

Licences: HotpotQA is CC BY-SA 4.0 (Yang et al., 2018). MuSiQue is CC BY 4.0 (Trivedi et al., 2022).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
from typing import Any

import httpx

from .corpus_text import ROOT

URL = "https://raw.githubusercontent.com/OSU-NLP-Group/HippoRAG/main/reproduce/dataset/{name}.json"
LICENCES = {"hotpotqa": "CC BY-SA 4.0", "musique": "CC BY 4.0"}
CACHE = ROOT / "external"


def download(name: str) -> Path:
    path = CACHE / f"{name}.json"
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        response = httpx.get(URL.format(name=name), follow_redirects=True, timeout=120)
        response.raise_for_status()
        response.json()  # refuse to keep a truncated or non-JSON reply
        part = path.with_suffix(".part")
        part.write_bytes(response.content)
        part.rename(path)
    return path


def _passages(name: str, row: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """(title, text, supporting) for every paragraph of one question."""
    if name == "musique":
        return [(p["title"], p["paragraph_text"], p["is_supporting"]) for p in row["paragraphs"]]
    gold = {title for title, _ in row["supporting_facts"]}
    return [(title, "".join(sentences), title in gold) for title, sentences in row["context"]]


def subset(name: str, rows: list[dict[str, Any]], count: int, seed: int) -> dict[str, Any]:
    """Seeded sample of questions plus one corpus of all their paragraphs, without duplicates."""
    chosen = random.Random(seed).sample(rows, min(count, len(rows)))
    corpus: dict[str, dict[str, str]] = {}
    questions = []
    for row in chosen:
        support: list[str] = []
        for title, text, supporting in _passages(name, row):
            key = "p" + hashlib.sha256(f"{title}\n{text}".encode()).hexdigest()[:16]
            corpus.setdefault(key, {"id": key, "title": title, "text": text})
            if supporting and key not in support:
                support.append(key)
        answers = [row["answer"], *row.get("answer_aliases", [])]
        questions.append({
            "id": str(row.get("_id") or row["id"]), "type": row.get("type") or f"{len(support)}_passages",
            "question": row["question"], "answers": [list(dict.fromkeys(answers))], "answerable": row.get("answerable", True),
            "groups": ["default"], "path": [],
            "evidence": [{"fact": i, "document": key, "quote": None} for i, key in enumerate(support)],
        })  # fmt: skip
    return {"name": name, "licence": LICENCES[name], "source": URL.format(name=name), "seed": seed,
            "questions": questions, "corpus": list(corpus.values())}  # fmt: skip


def load(name: str, count: int, seed: int) -> dict[str, Any]:
    path = download(name)
    data = subset(name, json.loads(path.read_bytes()), count, seed)
    return data | {"sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def write_corpus(data: dict[str, Any], out: Path) -> dict[str, Path]:
    """One text file per passage; the title is its first line."""
    out.mkdir(parents=True, exist_ok=True)
    paths = {}
    for passage in data["corpus"]:
        paths[passage["id"]] = out / f"{passage['id']}.txt"
        paths[passage["id"]].write_text(f"{passage['title']}\n\n{passage['text']}\n", encoding="utf-8")
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", default=list(LICENCES))
    parser.add_argument("--questions", type=int, default=25)
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()
    for dataset in args.names:
        built = load(dataset, args.questions, args.seed)
        gold = [len(q["evidence"]) for q in built["questions"]]
        print(f"{dataset} ({built['licence']}): {len(gold)} questions, {len(built['corpus'])} passages, "
              f"{sum(gold) / len(gold):.1f} supporting passages per question, sha256 {built['sha256']}")  # fmt: skip
