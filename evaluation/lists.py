"""Score questions that ask for every member of a set, or for their number, against gold/lists_*.jsonl.

Each question is one message to ChatService outside any conversation. Items are counted as in `conversations.list_counts`.
"""

from __future__ import annotations

from typing import Any

from . import metrics as m
from .adapter import System
from .conversations import list_counts
from .corpus_text import gold_rows
from .intents import interval
from .scoring import average, latency, leaks

USER = "evaluation-lists"


def count_right(answer: str, accepted: list[list[str]]) -> float:
    """The number must be in the first line of the answer that is not empty."""
    return m.answer_containment(next((line for line in answer.splitlines() if line.strip()), ""), accepted)


def run_lists(system: System, questions: list[dict[str, Any]]) -> dict[str, Any]:
    types = {row["id"]: row["type"] for row in gold_rows("clusters")}
    rows, counts, times, leaked = {}, [], [], 0
    for q in questions:
        reply = system.chat(q["question"], q["groups"], USER, None)
        times.append(reply.ms)
        leaked += leaks(q, reply, system)
        text = "" if reply.answer.abstained else m.without_markers(reply.answer.text)
        row = {"abstained": float(reply.answer.abstained)}
        if q["form"] == "count":
            row["count_accuracy"] = count_right(text, q["answers"])
        else:
            right, given, wanted = list_counts({**q, "message": q["question"], "rewrites": [q["question"]]}, text, types)
            counts.append((right, given, wanted))
            row |= {
                **m.prf(right, given, wanted)._asdict(),
                "complete": float(wanted == right),
                "exact": float(right == given == wanted),
            }
        rows[q["id"]] = row
    lists, numbers = ([row for row in rows.values() if key in row] for key in ("f1", "count_accuracy"))

    def spread(n: int, statistic: Any) -> dict[str, float]:
        return interval([str(i) for i in range(n)], statistic) if n else {}

    return {
        "lists": {
            "questions": len(lists), "items": sum(wanted for *_, wanted in counts), **{f"item_{k}": v for k, v in m.micro(counts)._asdict().items()},
            **{f"item_f1_{k}": v for k, v in spread(len(counts), lambda chosen: m.micro([counts[i] for i in chosen]).f1).items()},
            "mean_f1_per_question": average(lists).get("f1", 0.0),
            "complete": int(sum(row["complete"] for row in lists)), "complete_without_wrong_items": int(sum(row["exact"] for row in lists)),
            "abstained": int(sum(row["abstained"] for row in lists)),
        },
        "counts": {
            "questions": len(numbers), "count_accuracy": average(numbers).get("count_accuracy", 0.0),
            **spread(len(numbers), lambda chosen: sum(numbers[i]["count_accuracy"] for i in chosen) / len(chosen)),
            "abstained": int(sum(row["abstained"] for row in numbers)),
        },
        "latency": latency(times), "access_leaks": leaked, "per_question": rows,
    }  # fmt: skip
