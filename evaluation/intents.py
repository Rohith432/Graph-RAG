"""Score the message classifier against gold/intents_*.jsonl.

Every message is classified with has_history=True, so that the argument never gives the needs_history label away. Route and the
three flags are scored on gold questions only. A question sent to another gate counts as the route "none", because no search runs.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from .adapter import System
from .scoring import latency

FLAGS = ("needs_history", "comparison", "temporal")
LABELS = ("gate", "route", *FLAGS)
NO_ROUTE = "none"
SAMPLES = 2000


def class_scores(gold: Sequence[Any], predicted: Sequence[Any]) -> dict[str, dict[str, float]]:
    """Precision, recall and F1 of every class that occurs in the gold labels."""
    right, given, wanted = Counter(g for g, p in zip(gold, predicted, strict=True) if g == p), Counter(predicted), Counter(gold)
    return {
        str(label): {
            "gold": n, "predicted": given[label], "precision": right[label] / given[label] if given[label] else 0.0,
            "recall": right[label] / n, "f1": 2 * right[label] / (given[label] + n),
        }
        for label, n in wanted.items()
    }  # fmt: skip


def macro_f1(gold: Sequence[Any], predicted: Sequence[Any]) -> float:
    """Mean F1 over the gold classes."""
    rows = class_scores(gold, predicted)
    return sum(row["f1"] for row in rows.values()) / len(rows)


def interval(families: Sequence[str], statistic: Callable[[list[int]], float], *, samples: int = SAMPLES) -> dict[str, float]:
    """95% percentile bootstrap interval of a statistic of row numbers, resampling whole paraphrase families."""
    members: dict[str, list[int]] = {}
    for n, family in enumerate(families):
        members.setdefault(family, []).append(n)
    groups, rng = list(members.values()), np.random.default_rng(0)
    values = [statistic([n for g in rng.integers(0, len(groups), len(groups)) for n in groups[g]]) for _ in range(samples)]
    low, high = np.percentile(values, [2.5, 97.5])
    return {"low": float(low), "high": float(high)}


def _score(rows: list[dict[str, Any]], predicted: list[Any], name: str) -> dict[str, Any]:
    gold, families = [row[name] for row in rows], [row["family"] for row in rows]
    majority = Counter(gold).most_common(1)[0][0]
    # a debatable label counts as right when the classifier chose the listed alternative
    lenient = [g if p in row["also"].get(name, []) else p for row, g, p in zip(rows, gold, predicted, strict=True)]

    def f1(answers: list[Any]) -> Callable[[list[int]], float]:
        return lambda chosen: macro_f1([gold[n] for n in chosen], [answers[n] for n in chosen])

    ours, base, everything = f1(predicted), f1([majority] * len(rows)), list(range(len(rows)))
    confusion: dict[str, Counter] = {str(label): Counter() for label in dict.fromkeys(gold)}
    for g, p in zip(gold, predicted, strict=True):
        confusion[str(g)][str(p)] += 1
    return {
        "messages": len(rows), "macro_f1": ours(everything), **interval(families, ours),
        "macro_f1_accepting_alternatives": macro_f1(gold, lenient),
        "accuracy": sum(g == p for g, p in zip(gold, predicted, strict=True)) / len(rows),
        "majority_class": str(majority), "majority_macro_f1": base(everything), "majority_accuracy": gold.count(majority) / len(rows),
        "gain_over_majority": {
            "difference": ours(everything) - base(everything), **interval(families, lambda chosen: ours(chosen) - base(chosen)),
        },
        "per_class": class_scores(gold, predicted), "confusion": {g: dict(row) for g, row in confusion.items()},
    }  # fmt: skip


def run_intents(system: System, rows: list[dict[str, Any]]) -> dict[str, Any]:
    system.classify("What is this?", has_history=True)  # model loading is not part of the latency
    replies, times = [], []
    for row in rows:
        intent, ms = system.classify(row["text"], has_history=True)
        replies.append(intent)
        times.append(ms)
    questions = [(row, intent) for row, intent in zip(rows, replies, strict=True) if row["gate"] == "question"]
    asked = [row for row, _ in questions]
    labels = {"gate": _score(rows, [intent.gate for intent in replies], "gate")}
    labels["route"] = _score(asked, [i.route if i.gate == "question" else NO_ROUTE for _, i in questions], "route")
    for flag in FLAGS:
        labels[flag] = _score(asked, [getattr(intent, flag) for _, intent in questions], flag)

    def kept(hard: bool) -> dict[str, Any]:
        chosen = [intent.gate == "question" for row, intent in questions if row["hard_negative"] == hard]
        return {"questions": len(chosen), "kept_as_question": sum(chosen), "share": sum(chosen) / len(chosen)}

    return {
        "labels": labels, "questions_reaching_search": {"hard negatives": kept(True), "other questions": kept(False)},
        "decided_by": dict(Counter(intent.source for intent in replies)), "latency": latency(times),
        "per_message": {
            row["id"]: {"gate": i.gate, "route": i.route, **{flag: getattr(i, flag) for flag in FLAGS}, "source": i.source}
            for row, i in zip(rows, replies, strict=True)
        },
    }  # fmt: skip
