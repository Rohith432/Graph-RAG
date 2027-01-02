"""The evaluation runner against a stub application that knows the gold answers ("local") or nothing ("hybrid")."""

from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest
from graphrag.db import Database, now
from graphrag.models import Answer, Assertion, Chunk, Citation, Evidence, RetrievalResult, ScoredChunk

from evaluation import adapter, build_corpus, external, run, scoring, validate_gold
from evaluation.corpus_text import GOLD, ROOT, SOURCES, documents, file_hash, read_jsonl, source_text, use_suite, write_jsonl
from evaluation.metrics import facts_in

DOCS = documents()
QUESTIONS = {q["question"]: q for split in ("dev", "test") for q in read_jsonl(GOLD / f"questions_{split}.jsonl")}
LISTS = {q["question"]: q for q in read_jsonl(GOLD / "lists_dev.jsonl")}
ORACLE_MODES = ("local", "multi_hop", "auto")


class StubApp:
    """One chunk per document; entities and relationships copied from the gold files."""

    def __init__(self, settings):
        self.settings, self.db = settings, Database(settings.db_path)
        self.pipeline = self.retriever = self.graph = self
        self.generator = SimpleNamespace(name="stub", answer=self.answer)
        self.embedder = SimpleNamespace(name="stub")
        self.chat = SimpleNamespace(ask=self.chat_answer)
        self.leak = False

    # pipeline
    def settle_graph(self):
        pass

    def ingest_path(self, path, access_group="default", more_to_come=False):
        doc_id = next((d for d, doc in DOCS.items() if doc["file"] == path.name), None)
        text, key = (source_text(DOCS[doc_id]["source"]) if doc_id else path.read_text()), f"app-{path.stem}"
        with self.db.write() as con:
            con.execute(
                "INSERT INTO documents(id,filename,title,media_type,sha256,size_bytes,access_group,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (key, path.name, path.stem, "text/plain", key, 1, access_group, now(), now()),
            )
            con.execute("INSERT INTO chunks(id,document_id,ordinal,text,sha256) VALUES(?,?,0,?,?)", (f"c-{key}", key, text, key))
            for row in read_jsonl(GOLD / "entities.jsonl"):
                if row["document"] != doc_id:
                    continue
                con.execute(
                    "INSERT OR IGNORE INTO entities(id,type,name,norm_name) VALUES(?,?,?,'')",
                    (row["entity"], row["type"], row["name"]),
                )
                for n, surface in enumerate([row["name"], *row["aliases"]]):
                    con.execute(
                        "INSERT INTO mentions VALUES(?,?,?,?,?,0,1,1,'stub')",
                        (f"{key}-{row['entity']}-{n}", row["entity"], f"c-{key}", key, surface),
                    )
        return SimpleNamespace(status="done", document_id=key, error=None)

    # graph
    def assertions(self, groups, with_evidence=True):
        out = []
        for n, r in enumerate(read_jsonl(GOLD / "relations.jsonl")):
            if r["modality"] != "asserted":
                continue
            key = f"app-{DOCS[r['document']]['file'].rsplit('.', 1)[0]}"
            quote = Evidence(
                id=f"e{n}",
                assertion_id=f"a{n}",
                document_id=key,
                document_title="",
                chunk_id=f"c-{key}",
                quote=r["quote"],
                confidence=1,
                extractor="stub",
            )
            out.append(Assertion(
                id=f"a{n}", subject_id=r["source"], subject=r["source_name"], relation=r["relation"], raw_predicate="", object_id=r["target"],
                object=r["target_name"] or f"{r['literal']}-01", literal=bool(r["literal"]), polarity=r["polarity"], evidence=[quote],
            ))  # fmt: skip
        return out

    def validate(self):
        return []

    conflicts = communities = lambda self, groups: []

    # retriever and generator
    def retrieve(self, question, principal, mode="auto", top_k=None, use_cache=True):
        q = QUESTIONS[question]
        with self.db.connect() as con:
            rows = [
                dict(r)
                for r in con.execute(
                    "SELECT c.*, d.filename, d.access_group FROM chunks c JOIN documents d ON d.id=c.document_id ORDER BY c.id"
                )
            ]
        rows = [r for r in rows if self.leak or r["access_group"] in principal.groups]
        doc_of = {doc["file"]: doc_id for doc_id, doc in DOCS.items()}
        good = {r["id"] for r in rows if facts_in(doc_of[r["filename"]], r["text"], q["evidence"])}
        if mode in ORACLE_MODES:
            rows.sort(key=lambda r: r["id"] not in good)
        else:
            rows = [r for r in rows if r["id"] not in good]
        chunks = [
            ScoredChunk(chunk=Chunk(id=r["id"], document_id=r["document_id"], ordinal=0, text=r["text"], sha256=""), document_title="", score=1, sources={"stub": n})
            for n, r in enumerate(rows[:top_k])
        ]  # fmt: skip
        return RetrievalResult(question=question, mode="local" if mode == "auto" else mode, chunks=chunks)

    def answer(self, result, principal):
        q = QUESTIONS[result.question]
        if not q["answerable"]:
            return Answer(question=result.question, text="Not found", abstained=True, generator="stub")
        e, chunk = q["evidence"][0], result.chunks[0].chunk
        if e["quote"] not in chunk.text:
            return Answer(question=result.question, text="Something else", generator="stub")
        cite = Citation(n=1, document_id=chunk.document_id, document_title="", chunk_id=chunk.id, quote=e["quote"])
        return Answer(
            question=result.question, text=" and ".join(a[0] for a in q["answers"]) + " [1]", citations=[cite], generator="stub"
        )

    def chat_answer(self, question, principal, conversation_id, mode, top_k, use_cache):
        """Lists: every item, but without the last one for "ls-01" and with a bystander for "ls-02". Counts: one too many for "ct-01"."""
        q = LISTS[question]
        names = [aliases[0] for aliases in q["answers"]]
        if q["form"] == "count":
            text = f"There are {q['count'] + (q['id'] == 'ct-01')}."
        else:
            text = ", ".join(names[:-1] if q["id"] == "ls-01" else names + ["Deepwell Instruments"] * (q["id"] == "ls-02"))
        return SimpleNamespace(
            retrieval=RetrievalResult(question=question, mode="local"), answer=Answer(question=question, text=text, generator="stub"),
            turn=None, answer_cache_hit=False, intent=None,
        )  # fmt: skip


@pytest.fixture(autouse=True)
def default_suite():
    yield
    use_suite(ROOT)


@pytest.fixture
def stub(monkeypatch):
    monkeypatch.setattr(adapter.System.__init__, "__defaults__", (*adapter.System.__init__.__defaults__[:-1], StubApp))


def results(path):
    return json.loads((path / "results.json").read_text())


def test_gold_files_are_valid():
    assert validate_gold.problems(validate_gold.load()) == []


def test_validator_reports_broken_gold():
    gold = validate_gold.load()
    gold["relations"][0]["quote"] += " altered"
    gold["relations"][1]["relation"] = "BORN_IN"
    gold["questions"]["dev"][0]["id"] = gold["questions"]["test"][0]["id"]
    found = "\n".join(validate_gold.problems(gold))
    assert "not verbatim" in found and "signature" in found and "duplicate id" in found


def test_corpus_build_is_deterministic(tmp_path):
    first, second = (build_corpus.build(tmp_path / name) for name in "ab")
    assert len(first) == len(DOCS)
    assert file_hash(*first.values()) == file_hash(*second.values())


def test_graph_scores_an_oracle_perfectly(stub, tmp_path):
    out = run.main(["graph", "--split", "dev", "--out", str(tmp_path)])
    graph = results(out)["graph"]
    for name, row in graph["extraction"].items():
        assert row["precision"] == row["recall"] == 1, name
    assert graph["resolution"]["system"]["pairwise"]["f1"] == graph["provenance_coverage"] == graph["negated_recall"] == 1
    assert graph["resolution"]["exact_name_baseline"]["pairwise"]["recall"] < 1  # aliases need more than equal names
    assert not any(value for name, value in graph["traps"].items() if name.endswith("as_fact"))
    assert "Entity resolution" in (out / "report.md").read_text()


def test_retrieval_and_answers_compare_with_the_baseline(stub, tmp_path):
    data = results(run.main(["retrieval", "--split", "dev", "--modes", "hybrid", "local", "--out", str(tmp_path)]))["retrieval"]
    assert data["unmapped_evidence"] == []
    assert data["modes"]["local"]["questions"] == 34  # the answerable ones
    assert data["modes"]["local"]["mean"]["hit@1"] == 1 and data["modes"]["hybrid"]["mean"]["recall@10"] == 0
    headline = data["comparisons"]["recall@5"]["local"]
    assert headline["low"] > 0.9 and headline["p"] < 0.001
    assert all(mode["access_leaks"] == 0 for mode in data["modes"].values())

    out = run.main(["answers", "--split", "test", "--modes", "hybrid", "local", "--out", str(tmp_path)])
    answers = results(out)["answers"]["modes"]
    assert answers["local"]["abstention"] == {"precision": 1, "recall": 1, "false_abstain_rate": 0}
    assert answers["hybrid"]["mean"]["containment"] == 0 < answers["local"]["mean"]["containment"]
    report = (out / "report.md").read_text()
    assert "difference from hybrid" in report
    assert not any(q["question"] in report + (out / "results.json").read_text() for q in QUESTIONS.values())


def test_lists_and_counts(stub, tmp_path):
    out = run.main(["lists", "--split", "dev", "--out", str(tmp_path)])
    data = results(out)["lists"]
    lists, counts, items = data["lists"], data["counts"], sum(len(q["answers"]) for q in LISTS.values() if q["form"] == "list")
    assert lists["items"] == items
    assert lists["item_recall"] == pytest.approx((items - 1) / items)
    assert lists["item_precision"] == pytest.approx((items - 1) / items)  # one item missing, one bystander added
    assert (lists["complete"], lists["complete_without_wrong_items"]) == (lists["questions"] - 1, lists["questions"] - 2)
    assert counts["count_accuracy"] == pytest.approx(1 - 1 / counts["questions"])
    assert lists["item_f1_low"] < lists["item_f1"] < 1
    written = (out / "report.md").read_text() + (out / "results.json").read_text()
    assert "## Lists and counts" in written and not any(question in written for question in LISTS)


def test_validator_reports_broken_lists():
    gold = validate_gold.load()
    first, *_, count = gold["lists"]["dev"]
    first["list"]["items"][0] = "OGF"
    count["count"] += 1
    gold["lists"]["dev"][1]["evidence"][0]["quote"] += " altered"
    found = "\n".join(validate_gold.problems(gold))
    assert "ls-01: OGF has another type" in found and "the count disagrees" in found and "ls-02: quote is not verbatim" in found


def test_another_suite(stub, tmp_path):
    """Two of the documents as a suite of their own, with a test split only."""
    chosen, suite = {"d04", "d14"}, tmp_path / "other"
    for folder in ("corpus/sources", "gold"):
        (suite / folder).mkdir(parents=True)
    docs = [{**DOCS[d], "split": "test"} for d in sorted(chosen)]
    write_jsonl(suite / "corpus" / "documents.jsonl", docs)
    for doc in docs:
        shutil.copy(SOURCES / doc["source"], suite / "corpus" / "sources")
    for name in ("entities", "relations"):
        write_jsonl(suite / "gold" / f"{name}.jsonl", [r for r in read_jsonl(GOLD / f"{name}.jsonl") if r["document"] in chosen])
    clusters = [{**c, "documents": [d for d in c["documents"] if d in chosen]} for c in read_jsonl(GOLD / "clusters.jsonl")]
    write_jsonl(suite / "gold" / "clusters.jsonl", [c for c in clusters if c["documents"]])
    questions = [
        {**q, "split": "test", "path": []}
        for q in QUESTIONS.values()
        if q["evidence"] and {e["document"] for e in q["evidence"]} <= chosen
    ]
    write_jsonl(suite / "gold" / "questions_test.jsonl", questions)

    command = ["retrieval", "--suite", str(suite), "--modes", "hybrid", "local"]
    out = run.main([*command, "--split", "test"])
    data = results(out)
    assert out.parent == suite / "runs" and data["run"]["suite"] == "other"
    assert data["retrieval"]["modes"]["local"]["questions"] == len(questions) > 0
    assert set(documents()) == chosen and validate_gold.problems(validate_gold.load()) == []
    with pytest.raises(SystemExit, match="no questions_dev"):
        run.main([*command, "--split", "dev"])


def test_leaks_are_counted(stub, tmp_path):
    system, _ = run.corpus_system(tmp_path, "app")
    q = next(q for q in QUESTIONS.values() if q["groups"] == ["default"])
    assert scoring.leaks(q, system.ask(q["question"], q["groups"], "local"), system) == 0
    system.app.leak = True  # the stub now ignores access groups
    reply = system.app.retrieve(q["question"], system.principal(q["groups"]), "local", len(DOCS))
    assert scoring.leaks(q, adapter.Reply(reply, None, 0.0), system) == 2


def test_ablations_run(stub, tmp_path):
    out = run.main(["ablation", "--split", "dev", "--out", str(tmp_path)])
    ablations = results(out)["ablations"]
    assert set(ablations) == set(run.ABLATIONS)
    assert set(ablations["ppr_damping"]["variants"]) == {f"ppr_damping={d}" for d in run.DAMPING}
    assert ablations["communities"]["variants"]["leiden"]["modularity"] > 0
    assert ablations["cache"]["answers_identical_with_and_without_cache"] is True


def test_external_subset_and_run(stub, tmp_path, monkeypatch):
    rows = [
        {"id": f"m{n}", "question": f"q{n}?", "answer": "Oslo", "answer_aliases": ["Oslo city"], "answerable": True,
         "paragraphs": [{"title": "Shared", "paragraph_text": "Same everywhere.", "is_supporting": False},
                        {"title": f"T{n}", "paragraph_text": f"Fact {n}.", "is_supporting": True}]}
        for n in range(6)
    ]  # fmt: skip
    data = external.subset("musique", rows, 3, seed=1)
    assert data == external.subset("musique", rows, 3, seed=1)
    assert len(data["corpus"]) == 4  # the shared paragraph once, plus one per question
    assert data["questions"][0]["answers"] == [["Oslo", "Oslo city"]]
    hotpot = {"_id": "h", "question": "q?", "answer": "x", "type": "bridge", "supporting_facts": [["A", 0], ["B", 1]],
              "context": [["A", ["One. ", "Two."]], ["B", ["Three."]], ["C", ["Four."]]]}  # fmt: skip
    assert [len(q["evidence"]) for q in external.subset("hotpotqa", [hotpot], 1, 0)["questions"]] == [2]

    source = tmp_path / "musique.json"
    source.write_text(json.dumps(rows))
    monkeypatch.setattr(external, "download", lambda name: source)
    monkeypatch.setattr(
        StubApp, "retrieve", lambda self, q, p, mode="auto", top_k=None, use_cache=True: RetrievalResult(question=q, mode="local")
    )
    monkeypatch.setattr(StubApp, "answer", lambda self, r, p: Answer(question=r.question, text="Oslo", generator="stub"))
    out = run.main(
        ["external", "--datasets", "musique", "--questions", "3", "--modes", "hybrid", "auto", "--out", str(tmp_path / "out")]
    )
    answers = results(out)["datasets"]["musique"]["answers"]["modes"]["auto"]
    assert answers["mean"]["exact_match"] == 1 and answers["questions"] == 3
