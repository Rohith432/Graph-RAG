"""Intent and conversation evaluation against stubs that read the gold files: an oracle, and versions of it with one known fault."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from graphrag.models import (
    Answer,
    Chunk,
    Citation,
    Conversation,
    Intent,
    QueryResponse,
    RetrievalResult,
    Rewrite,
    ScoredChunk,
    Turn,
    TurnInfo,
)

from evaluation import adapter, conversations, intents, metrics, run, validate_gold
from evaluation.corpus_text import GOLD, documents, named_entities, normalise, read_jsonl, source_text

DOCS = documents()
INTENTS = {row["text"]: row for split in ("dev", "test") for row in read_jsonl(GOLD / f"intents_{split}.jsonl")}
CONVERSATIONS = [c for split in ("dev", "test") for c in read_jsonl(GOLD / f"conversations_{split}.jsonl")]
MESSAGES = {t["message"]: t for c in CONVERSATIONS for t in c["turns"]}
STANDALONE = {}
for turn in sorted(MESSAGES.values(), key=lambda t: t["should_clarify"]):  # an answerable turn wins over a clarifying one
    for text in turn["rewrites"]:
        STANDALONE.setdefault(normalise(text), turn)


class StubApp:
    """Answers from the gold files when the text is a standalone question, or when it follows its own earlier turns."""

    fault = ""

    def __init__(self, settings):
        self.settings = settings
        self.chat = self.conversations = self.intents = self.pipeline = self
        self.embedder = self.generator = SimpleNamespace(name="stub")
        self.threads, self.remembered, self.last_message = {}, [], None
        self.texts = {doc_id: source_text(doc["source"]) for doc_id, doc in DOCS.items()}

    # pipeline and database, as far as the evaluation reads them
    def ingest_path(self, path, access_group="default", more_to_come=False):
        doc_id = next(d for d, doc in DOCS.items() if doc["file"] == path.name)
        return SimpleNamespace(status="done", document_id=f"app-{doc_id}", error=None)

    def settle_graph(self):
        pass

    # classifier
    def classify(self, message, *, has_history=False):
        row = INTENTS.get(message)
        if row is None or self.fault == "all_lookup":
            return Intent()
        return Intent(gate=row["gate"], route=row["route"] or "lookup", **{f: row[f] for f in intents.FLAGS})

    # conversation store
    def create(self, principal, title=""):
        key = f"k{len(self.threads)}"
        self.threads[key] = (principal.name, [])
        return Conversation(id=key, title=title, created_at="", updated_at="")

    def _own(self, principal, key):
        return self.fault == "open_store" or self.threads[key][0] == principal.name

    def list(self, principal):
        return [Conversation(id=k, title="", created_at="", updated_at="") for k in self.threads if self._own(principal, k)]

    def get(self, principal, key):
        return next((c for c in self.list(principal) if c.id == key), None)

    def turns(self, principal, key, limit=None):
        return self.threads[key][1] if self._own(principal, key) else []

    def facts(self, principal):
        return []

    # chat
    def ask(self, question, principal, conversation_id=None, mode="auto", top_k=None, use_cache=True):
        if conversation_id and not self._own(principal, conversation_id):
            raise LookupError("no such conversation")
        history = self.threads[conversation_id][1] if conversation_id else []
        turn = self._turn(question, history)
        standalone, clarify = question, None
        if turn and conversation_id:
            if turn["should_clarify"]:
                clarify = "Which one do you mean?"
            elif turn["gate"] == "question" and self.fault != "no_rewrite":
                standalone = turn["rewrites"][0]
        if self.fault == "shared_focus" and conversation_id:
            if not history and self.last_message and not turn:
                standalone = f"{question} Kelpie"
            self.last_message = question
        found = STANDALONE.get(normalise(standalone)) if not clarify else None
        groups = principal.groups if self.fault != "no_access_check" else {"default", "restricted"}
        quotes = [e for e in found["evidence"] if DOCS[e["document"]]["access_group"] in groups] if found else []
        intent = (
            Intent(gate=turn["gate"], route=turn["route"] or "lookup", needs_history=bool(turn["needs_history"]))
            if turn
            else Intent()
        )
        if turn and turn["gate"] == "recall":
            text, quotes = turn["answers"][0][0], []
        elif quotes:
            text = (str(found["count"]) if found["count"] is not None else ", ".join(a[0] for a in found["answers"])) + " [1]"
        else:
            text = clarify or "Not found in the documents."
        answer = Answer(
            question=question, text=text, abstained=not quotes, generator="stub",
            citations=[Citation(n=1, document_id=f"app-{e['document']}", document_title="", chunk_id=e["document"], quote=e["quote"]) for e in quotes],
        )  # fmt: skip
        chunks = [
            ScoredChunk(chunk=Chunk(id=d, document_id=f"app-{d}", ordinal=0, text=self.texts[d], sha256=""), document_title="", score=1)
            for d in dict.fromkeys(e["document"] for e in quotes)
        ]  # fmt: skip
        response = QueryResponse(
            answer=answer, retrieval=RetrievalResult(question=standalone, mode="local", chunks=chunks), trace=[], intent=intent
        )
        if conversation_id:
            rewrite = Rewrite(original=question, standalone=standalone, changed=standalone != question, clarify=clarify)
            history.append(
                Turn(id="", conversation_id=conversation_id, ordinal=len(history), question=question, standalone=standalone, intent=intent, created_at="")
            )  # fmt: skip
            response.turn = TurnInfo(
                conversation_id=conversation_id, turn_id="", ordinal=len(history), intent=intent, rewrite=rewrite
            )
        return response

    def _turn(self, question, history):
        """The gold turn, if the conversation so far is the one that the gold file describes."""
        said = [t.question for t in history]
        for c in CONVERSATIONS:
            messages = [t["message"] for t in c["turns"]]
            if messages[: len(said) + 1] == [*said, question]:
                return c["turns"][len(said)]
        return None


class StubSystem(adapter.System):
    def chunks(self):
        return {doc_id: (doc_id, self.app.texts[doc_id]) for doc_id in DOCS}


@pytest.fixture
def stub(monkeypatch):
    monkeypatch.setattr(StubApp, "fault", "")
    monkeypatch.setattr(run, "System", lambda path, overrides=None, **kw: StubSystem(path, overrides or {}, build=StubApp))


def evaluate(command, split, out):
    path = run.main([command, "--split", split, "--out", str(out)])
    return json.loads((path / "results.json").read_text())[command], (path / "report.md").read_text()


# ---------- metrics ----------
def test_class_scores_by_hand():
    gold, predicted = ["a", "a", "a", "b"], ["a", "a", "b", "c"]
    rows = intents.class_scores(gold, predicted)
    assert rows["a"]["precision"] == 1 and rows["a"]["recall"] == pytest.approx(2 / 3) and rows["a"]["f1"] == pytest.approx(0.8)
    assert rows["b"]["f1"] == 0 and set(rows) == {"a", "b"}
    assert intents.macro_f1(gold, predicted) == pytest.approx(0.4)


def test_cluster_bootstrap_keeps_the_mean_and_widens_for_dependent_turns():
    a, b, one = [1.0] * 10 + [0.0] * 10, [0.0] * 20, list(range(20))
    independent, clustered = metrics.cluster_bootstrap(a, b, one), metrics.cluster_bootstrap(a, b, [n // 10 for n in one])
    assert independent["difference"] == clustered["difference"] == 0.5
    assert clustered["high"] - clustered["low"] > independent["high"] - independent["low"]


def test_shared_surnames_and_longest_names():
    assert named_entities("Is Lindqvist at the Port Halvern Harbour Trust?") == [frozenset({"HL", "EL"}), frozenset({"HT"})]
    turn = {"message": "Where was he born?", "carry": [["TB"]], "may_carry": ["CV"], "avoid": ["QB"]}
    assert conversations.carry_counts(turn, "Where was Brandt born?")["wanted_found"] == 0  # two people have that name
    assert conversations.carry_counts(turn, "Where was Brandt born?")["added_right"] == 1
    assert conversations.carry_counts(turn, "Where was CVIES born?")["added"] == 0  # allowed, but neither right nor wrong
    exact = conversations.carry_counts(turn, "Where was Tomasz Brandt of Quillon and Kelpie born?")
    assert exact == {"added": 3, "added_right": 1, "wanted": 1, "wanted_found": 1, "to_avoid_added": 1}


def test_list_counts():
    turn = {"message": "Who belongs to the OGF?", "rewrites": ["Who belongs to the OGF?"], "answers": [["Tessera Analytics"], ["Fennimore"]], "list": {"items": ["TA", "FL"], "optional": ["PR"], "types": ["ORGANIZATION"]}}  # fmt: skip
    types = {row["id"]: row["type"] for row in read_jsonl(GOLD / "clusters.jsonl")}
    answer = "The OGF has Fennimore Labs, Corvane Hydro and Pelagic Robotics in Vellin."
    assert conversations.list_counts(turn, answer, types) == (1, 2, 2)
    assert conversations.list_counts(turn, "", types) == (0, 0, 2)


# ---------- commands ----------
@pytest.mark.parametrize("split", ["dev", "test"])
def test_intent_oracle_is_perfect(stub, tmp_path, split):
    result, report = evaluate("intents", split, tmp_path)
    assert all(row["macro_f1"] == row["accuracy"] == 1 for row in result["labels"].values())
    assert result["questions_reaching_search"]["hard negatives"]["share"] == 1
    assert "Rows: gold" in report and not any(f"| {text} |" in report for text in INTENTS)


def test_intent_majority_answer_equals_the_baseline(stub, tmp_path, monkeypatch):
    monkeypatch.setattr(StubApp, "fault", "all_lookup")
    gate = evaluate("intents", "dev", tmp_path)[0]["labels"]["gate"]
    assert gate["macro_f1"] == gate["majority_macro_f1"] < 0.2 and gate["accuracy"] == gate["majority_accuracy"]
    assert gate["gain_over_majority"] == {"difference": 0, "low": 0, "high": 0}
    assert gate["confusion"]["forget"] == {"question": 5}


@pytest.mark.parametrize("split", ["dev", "test"])
def test_conversation_oracle_is_perfect(stub, tmp_path, split):
    result, report = evaluate("conversations", split, tmp_path)
    app, raw = result["systems"]["app"], result["systems"]["raw"]
    assert result["unmapped_evidence"] == []
    for name in ("containment", "citation_validity", "list_precision", "list_recall", "count_accuracy", "abstention_recall"):
        assert app[name] == 1, name
    assert app["recall@5"] == result["systems"]["gold"]["recall@5"] == 1 > raw["recall@5"]
    assert app["access_leaks"] == app["abstention_false_abstain_rate"] == 0
    carried = result["rewriting"]["carried_entities"]["all turns"]
    assert carried["precision"] == carried["recall"] == result["rewriting"]["changed_when_history_is_needed"] == 1
    assert result["clarification"]["precision"] == result["clarification"]["recall"] == 1
    assert result["understanding"]["gate"]["accuracy"] == result["understanding"]["recall_containment"] == 1
    headline = result["comparisons"]["turns that need history"]["recall@5"]
    assert headline["app"]["low"] > 0 and headline["gold, from app"]["difference"] == 0
    isolation = result["isolation"]
    assert isolation.pop("foreign_conversation_refused") == {"LookupError": result["conversations"]}
    assert isolation.pop("follow_ups_by_a_stranger") > 0 and not any(isolation.values())
    texts = report + json.dumps(result)
    assert not any(len(message) > 12 and message in texts for message in MESSAGES)


def test_missing_rewrite_scores_like_the_raw_message(stub, tmp_path, monkeypatch):
    monkeypatch.setattr(StubApp, "fault", "no_rewrite")
    result = evaluate("conversations", "dev", tmp_path)[0]
    assert result["comparisons"]["turns that need history"]["recall@5"]["app"]["difference"] == 0
    assert result["rewriting"]["carried_entities"]["all turns"]["recall"] == 0
    assert result["comparisons"]["turns that need history"]["containment"]["gold, from app"]["low"] > 0


def test_faults_in_isolation_are_reported(stub, tmp_path, monkeypatch):
    monkeypatch.setattr(StubApp, "fault", "open_store")
    isolation = evaluate("conversations", "dev", tmp_path)[0]["isolation"]
    assert isolation["foreign_conversation_answered"] == isolation["foreign_conversation_altered"] == 8
    assert isolation["other_users_listed"] == isolation["other_users_opened"] == 8 and isolation["other_users_turns"] > 8
    monkeypatch.setattr(StubApp, "fault", "shared_focus")
    isolation = evaluate("conversations", "dev", tmp_path)[0]["isolation"]
    assert isolation["names_from_nowhere"] > 0


# ---------- gold files ----------
def test_validator_reports_broken_labels():
    gold = validate_gold.load()
    gold["intents"]["dev"][0]["family"] = gold["intents"]["test"][0]["family"]
    gold["intents"]["dev"][1]["text"] = "Who were the speakers at the energy summits?"
    gold["intents"]["dev"][2]["route"] = "lookup"
    turns = gold["conversations"]["test"][0]["turns"]
    turns[1]["evidence"][0]["quote"] += " altered"
    turns[2]["rewrites"][0] = "Who looks after the database now?"
    turns[4]["list"]["items"].append("KE")
    gold["conversations"]["test"][5]["turns"][2]["count"] = 11
    gold["conversations"]["test"][11]["turns"][0]["evidence"][0] |= {
        "document": "d17", "quote": "She has a team of six.",
    }  # fmt: skip
    found = "\n".join(validate_gold.problems(gold))
    for expected in ("is in both splits", "near-duplicate", "bad gate or route", "not verbatim in d03", "does not carry SD",
                     "list items", "count disagrees", "outside the reader's groups"):  # fmt: skip
        assert expected in found, expected
