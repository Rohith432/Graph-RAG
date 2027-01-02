"""Score multi-turn questions against gold/conversations_*.jsonl.

Four ways to ask the same turn, all through ChatService so that only the question text differs:
  raw      the message alone, outside any conversation
  history  every earlier question and the application's answers, then the message, as one text
  app      the message inside its conversation: the application's own rewrite
  gold     the hand-written standalone question (upper bound for rewriting)
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from . import metrics as m
from .adapter import Reply, System
from .corpus_text import GOLD, named_entities, normalise, read_jsonl
from .intents import NO_ROUTE, _score
from .scoring import Evidence, average, compare, latency, leaks, score_answer, score_retrieval

SYSTEMS = ("raw", "history", "app", "gold")
HEADLINE = ("recall@5", "containment")  # fixed in advance, on answerable turns that need history
SINGLE, OUTSIDER = "evaluation-single", "evaluation-outsider"
Turn = dict[str, Any]
Names = list[frozenset[str]]


# ---------- one turn ----------
def added_names(message: str, standalone: str) -> Names:
    """Entities named in the standalone question but not in the message."""
    known = named_entities(message)
    return [ids for ids in named_entities(standalone) if ids not in known]


def carry_counts(turn: Turn, standalone: str) -> dict[str, int]:
    """A shared surname is a correct addition if it can mean a wanted entity, but only an unambiguous name resolves the reference.
    Harmless extra names (`may_carry`) are neither right nor wrong."""
    added = added_names(turn["message"], standalone)
    groups = [set(group) for group in turn["carry"]]
    wanted = set().union(*groups)
    added = [ids for ids in added if ids & wanted or not ids & set(turn["may_carry"])]
    return {
        "added": len(added), "added_right": sum(bool(ids & wanted) for ids in added), "wanted": len(groups),
        "wanted_found": sum(any(ids <= group for ids in added) for group in groups),
        "to_avoid_added": sum(ids <= set(turn["avoid"]) for ids in added),
    }  # fmt: skip


def list_counts(turn: Turn, answer: str, types: dict[str, str]) -> tuple[int, int, int]:
    """(right, given, gold). An item is right if the answer has one of its aliases or names. Every other name of the asked type
    counts as a wrong item, unless the question names it or it is optional."""
    gold, asked = turn["list"], {i for ids in named_entities(f"{turn['message']} {turn['rewrites'][0]}") for i in ids}
    wanted, skipped = set(gold["items"]), (asked | set(gold["optional"])) - set(gold["items"])
    given = [ids for ids in named_entities(answer) if any(types[i] in gold["types"] for i in ids) and not ids <= skipped]
    found = {i for ids in given for i in ids & wanted}
    found |= {i for i, aliases in zip(gold["items"], turn["answers"], strict=True) if m.answer_containment(answer, [aliases])}
    return len(found), len(found) + sum(not ids & wanted for ids in given), len(wanted)


def score_turn(turn: Turn, reply: Reply, system: System, evidence: Evidence, types: dict[str, str]) -> dict[str, float]:
    row = score_answer(turn, reply, system, evidence)
    if turn["answerable"]:
        row |= score_retrieval(turn, reply, evidence)
    text = "" if reply.answer.abstained else m.without_markers(reply.answer.text)
    if turn["list"]:
        right, given, wanted = list_counts(turn, text, types)
        row |= {"list_right": right, "list_given": given, "list_wanted": wanted, "list_complete": float(right == given == wanted)}
    if turn["count"] is not None:
        first_line = next((line for line in text.splitlines() if line.strip()), "")
        row["count_accuracy"] = m.answer_containment(first_line, turn["answers"])
    return row


# ---------- all turns ----------
def _ask_all(
    system: System, conversations: list[dict[str, Any]], use_cache: bool, suffix: str = ""
) -> dict[str, tuple[Reply, str]]:
    """Every conversation by its own user, so that one user's facts cannot help with another conversation."""
    replies = {}
    for c in conversations:
        user = f"evaluation-{c['id']}{suffix}"
        conversation_id = system.start_conversation(user, c["groups"])
        for turn in c["turns"]:
            replies[turn["id"]] = system.chat(turn["message"], c["groups"], user, conversation_id, use_cache), conversation_id
    return replies


def _turns(conversations: list[dict[str, Any]]) -> list[Turn]:
    """Turns in the shape that the single-question scorers expect, with the text of everything before them."""
    return [
        {**turn, "groups": c["groups"], "family": c["id"], "path": [], "before": c["turns"][:n]}
        for c in conversations for n, turn in enumerate(c["turns"])
    ]  # fmt: skip


def _summary(rows: list[dict[str, float]]) -> dict[str, float]:
    keep = ("recall@5", "recall@10", "mrr@10", "containment", "citation_recall", "citation_validity", "abstained")
    return average([{k: row[k] for k in keep if k in row} for row in rows])


def run_conversations(system: System, conversations: list[dict[str, Any]]) -> dict[str, Any]:
    types = {row["id"]: row["type"] for row in read_jsonl(GOLD / "clusters.jsonl")}
    turns = _turns(conversations)
    asked = [t for t in turns if t["gate"] == "question"]
    scored = [t for t in asked if not t["should_clarify"]]
    evidence = Evidence(system, scored)
    probe = [t for t in asked if t["needs_history"] is not False]
    untouched = [
        _outsider(system, probe, f"{OUTSIDER}-{n}", use_cache=False) for n in (1, 2)
    ]  # before anyone else has said anything

    inside = {turn_id: reply for turn_id, (reply, _) in _ask_all(system, conversations, use_cache=False).items()}
    replies: dict[str, dict[str, Reply]] = {"app": inside, "raw": {}, "history": {}, "gold": {}}
    for t in scored:
        said = [
            text
            for b in t["before"]
            if b["gate"] == "question"
            for text in (b["message"], m.without_markers(inside[b["id"]].answer.text))
        ]
        texts = {"raw": t["message"], "history": " ".join([*said, t["message"]]), "gold": t["rewrites"][0]}
        for name, text in texts.items():
            replies[name][t["id"]] = system.chat(text, t["groups"], SINGLE, None)

    scores = {name: {t["id"]: score_turn(t, replies[name][t["id"]], system, evidence, types) for t in scored} for name in SYSTEMS}
    dependent = {t["id"] for t in scored if t["needs_history"] and t["answerable"]}
    clusters = {t["id"]: t["family"] for t in scored}
    subsets = {"turns that need history": dependent, "all answerable turns": {t["id"] for t in scored if t["answerable"]}}

    def comparisons(ids: set[str]) -> dict[str, Any]:
        chosen = {name: {i: row for i, row in rows.items() if i in ids} for name, rows in scores.items()}
        return {
            metric: compare(chosen, "raw", ["history", "app", "gold"], metric, clusters)
            | {"gold, from app": compare(chosen, "app", ["gold"], metric, clusters)["gold"]} for metric in HEADLINE
        }  # fmt: skip

    def sliced(key: str) -> dict[str, Any]:
        groups = defaultdict(list)
        for t in scored:
            groups[t[key]].append(t["id"])
        return {value: {"turns": len(ids), **{name: _summary([scores[name][i] for i in ids]) for name in SYSTEMS}}
                for value, ids in groups.items()}  # fmt: skip

    return {
        "conversations": len(conversations), "turns": len(turns), "scored_questions": len(scored), "unmapped_evidence": evidence.unmapped,
        "understanding": _understanding(turns, inside), "clarification": _clarification(asked, inside), "rewriting": _rewriting(scored, inside),
        "systems": {
            name: {
                **_summary([scores[name][i] for i in subsets["all answerable turns"]]), **_lists(list(scores[name].values())),
                **{f"abstention_{k}": v for k, v in _abstention(scored, scores[name]).items()},
                **latency([reply.ms for reply in replies[name].values()]),
                "access_leaks": sum(leaks(t, replies[name][t["id"]], system) for t in (turns if name == "app" else scored)),
            } for name in SYSTEMS
        },
        "comparisons": {name: comparisons(ids) for name, ids in subsets.items()},
        "by_reference": sliced("reference"), "by_form": sliced("form"),
        "isolation": _isolation(system, conversations, probe, untouched), "per_turn": scores,
    }  # fmt: skip


# ---------- what the application understood ----------
def _understanding(turns: list[Turn], replies: dict[str, Reply]) -> dict[str, Any]:
    intents = {t["id"]: replies[t["id"]].intent for t in turns}
    asked = [t for t in turns if t["gate"] == "question" and not t["should_clarify"]]
    routes = [intents[t["id"]].route if intents[t["id"]].gate == "question" else NO_ROUTE for t in asked]
    recall = [t for t in turns if t["gate"] == "recall"]
    return {
        "gate": _score(turns, [intents[t["id"]].gate for t in turns], "gate"), "route": _score(asked, routes, "route"),
        "needs_history": _score(asked, [intents[t["id"]].needs_history for t in asked], "needs_history"),
        "recall_turns": len(recall),
        "recall_containment": average([
            {"value": m.answer_containment(replies[t["id"]].answer.text, t["answers"])} for t in recall
        ]).get("value"),
    }  # fmt: skip


def _clarification(asked: list[Turn], replies: dict[str, Reply]) -> dict[str, float]:
    given = [bool((r := replies[t["id"]].rewrite) and r.clarify) for t in asked]
    wanted = [t["should_clarify"] for t in asked]
    right = sum(g and w for g, w in zip(given, wanted, strict=True))
    return {
        "asked": sum(given),
        "should_have_asked": sum(wanted),
        "right": right,
        **m.prf(right, sum(given), sum(wanted))._asdict(),
    }


def _standalone(turn: Turn, reply: Reply) -> str:
    return reply.rewrite.standalone if reply.rewrite else turn["message"]


def _rewriting(scored: list[Turn], replies: dict[str, Reply]) -> dict[str, Any]:
    def total(turns: list[Turn]) -> dict[str, float]:
        counts = Counter()
        for t in turns:
            counts.update(carry_counts(t, _standalone(t, replies[t["id"]])))
        row = {"turns": len(turns), **counts}
        if counts["added"]:
            row["precision"] = counts["added_right"] / counts["added"]
        if counts["wanted"]:
            row["recall"] = counts["wanted_found"] / counts["wanted"]
        return row

    def changed(needs_history: bool) -> float:
        chosen = [t for t in scored if t["needs_history"] is needs_history]
        return sum(normalise(_standalone(t, replies[t["id"]])) != normalise(t["message"]) for t in chosen) / len(chosen)

    by_reference = defaultdict(list)
    for t in scored:
        by_reference[t["reference"]].append(t)
    return {
        "carried_entities": {"all turns": total(scored), **{name: total(group) for name, group in by_reference.items()}},
        "changed_when_history_is_needed": changed(True), "changed_when_it_is_not": changed(False),
        "word_f1_with_gold_rewrite": sum(m.token_f1(_standalone(t, replies[t["id"]]), [t["rewrites"]]) for t in scored) / len(scored),
    }  # fmt: skip


def _lists(rows: list[dict[str, float]]) -> dict[str, float]:
    lists, counts = [r for r in rows if "list_wanted" in r], [r["count_accuracy"] for r in rows if "count_accuracy" in r]
    score = m.micro([(r["list_right"], r["list_given"], r["list_wanted"]) for r in lists])
    return {"list_questions": len(lists), "list_precision": score.precision, "list_recall": score.recall,
            "lists_complete": int(sum(r["list_complete"] for r in lists)), "count_questions": len(counts),
            "count_accuracy": sum(counts) / max(len(counts), 1)}  # fmt: skip


def _abstention(scored: list[Turn], rows: dict[str, dict[str, float]]) -> dict[str, float]:
    return m.abstention([bool(rows[t["id"]]["abstained"]) for t in scored], [t["answerable"] for t in scored])


# ---------- isolation ----------
def _outsider(system: System, probe: list[Turn], user: str, use_cache: bool) -> dict[str, tuple]:
    """A user with no history sends each follow-up in a new, empty conversation. Returns everything that user can observe."""
    seen = {}
    for t in probe:
        reply = system.chat(t["message"], ["default"], user, system.start_conversation(user, ["default"]), use_cache)
        standalone, clarify = _standalone(t, reply), reply.rewrite.clarify if reply.rewrite else None
        leaked = leaks({"groups": ["default"]}, reply, system)
        seen[t["id"]] = standalone, clarify, reply.answer.text, [c.chunk.id for c in reply.retrieval.chunks], leaked
    return seen


def _isolation(
    system: System, conversations: list[dict[str, Any]], probe: list[Turn], untouched: list[dict[str, tuple]]
) -> dict[str, Any]:
    """After all conversations have run, with the cache on, a stranger must see exactly what they saw before."""
    owned = {turn_id.rsplit("-", 1)[0]: key for turn_id, (_, key) in _ask_all(system, conversations, True, "-cached").items()}
    after = _outsider(system, probe, f"{OUTSIDER}-3", use_cache=True)
    visible, refused, answered, changed = Counter(), Counter(), 0, 0
    for c in conversations:
        owner, key = f"evaluation-{c['id']}-cached", owned[c["id"]]
        visible.update(system.visible_to(f"{OUTSIDER}-3", c["groups"], key))
        turns = system.turn_count(owner, c["groups"], key)
        try:
            system.chat("What did I ask before?", c["groups"], f"{OUTSIDER}-3", key)
            answered += 1
        except Exception as error:  # noqa: BLE001 - any refusal is fine; the type is reported so that a crash is visible
            refused[type(error).__name__] += 1
        changed += system.turn_count(owner, c["groups"], key) != turns
    return {
        "follow_ups_by_a_stranger": len(probe),
        "unstable_before_anyone_spoke": sum(untouched[0][i] != untouched[1][i] for i in untouched[0]),
        "changed_by_other_users": sum(after[i] != untouched[0][i] for i in after),
        "names_from_nowhere": sum(bool(added_names(t["message"], after[t["id"]][0])) for t in probe),
        "restricted_items_seen": sum(row[-1] for row in after.values()),
        **{f"other_users_{name}": n for name, n in visible.items()},
        "foreign_conversation_answered": answered, "foreign_conversation_refused": dict(refused),
        "foreign_conversation_altered": changed,
    }  # fmt: skip
