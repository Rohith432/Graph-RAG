"""The whole program through HTTP: graphrag.app.build behind a real server, small invented documents, no network, no key."""

from __future__ import annotations

import io
import json
import re
import shutil
import socket
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import docx
import httpx
import openpyxl
import pptx
import pytest
import uvicorn
from graphrag.api import create_app
from graphrag.app import build
from graphrag.config import Settings
from graphrag.llm import client as llm_client
from graphrag.llm.ledger import CATALOG
from graphrag.models import Principal
from graphrag.retrieval import engine
from graphrag.security.principals import Principals
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[2]
MODES = ("auto", "local", "global", "multi_hop", "hybrid", "vector", "keyword")
KEY = "sk-integration-test"

ORCHID = [
    "Orchid Robotics is headquartered in Bergen. Orchid Robotics develops Petal.",
    "Mira Solberg is the CEO of Orchid Robotics. Mira Solberg previously worked for Tideline Energy.",
    "Petal uses RustDB for storage. The Petal team ships a release every spring.",
]
ORCHID_EDITED = [ORCHID[0], "Jonas Vik is the CEO of Orchid Robotics. Jonas Vik was born in Tromsø.", ORCHID[2]]
OTHERS = {
    "tideline.txt": "Tideline Energy acquired Kelp Systems in 2021. Tideline Energy is headquartered in Stavanger.",
    "kelp.md": "# Kelp Systems\n\nKelp Systems develops Anchor. Anchor uses RustDB.\n\n## People\n\nPaula Reyes works for Kelp Systems.",
}
QUESTIONS = (
    "Who is the CEO of Orchid Robotics?",
    "Where is Orchid Robotics headquartered?",
    "Which company acquired Kelp Systems?",
    "How is Petal connected to RustDB?",
    "What are the main themes?",
)


class Server:
    """One run of the program over a data directory. Leaving the block stops it, as Ctrl-C does."""

    def __init__(self, data: Path, **settings):
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        options = {"data_dir": data, "model_dir": ROOT / "models", "embedder": "hashing", "port": port, **settings}
        self.services = build(Settings(_env_file=None, **options))
        token = Principals(self.services.db).ensure_local_admin(data)
        app = create_app(self.services)
        self._server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self.http = httpx.Client(
            base_url=f"http://127.0.0.1:{port}/api", headers={"X-GraphRAG-Token": token}, timeout=60, trust_env=False
        )

    def __enter__(self) -> Server:
        self._thread.start()
        wait(lambda: self._server.started)
        return self

    def __exit__(self, *_) -> None:
        self.http.close()
        self._server.should_exit = True
        self._thread.join(40)
        assert not self._thread.is_alive()

    def get(self, path: str):
        response = self.http.get(path)
        assert response.status_code == 200, (path, response.text)
        return response.json()

    def upload(self, files: dict[str, bytes | str]) -> list[dict]:
        """Jobs in their final state."""
        response = self.http.post("/documents", files=[("files", item) for item in files.items()])
        assert response.status_code == 202, response.text
        return self.finished([job["id"] for job in response.json()["jobs"]])

    def finished(self, ids: list[str]) -> list[dict]:
        def done():
            jobs = {job["id"]: job for job in self.get("/jobs")["jobs"]}
            found = [jobs[i] for i in ids]
            return found if all(job["status"] not in ("queued", "running") for job in found) else None

        return wait(done)

    def ask(self, question: str, mode: str = "auto", **more) -> dict:
        response = self.http.post("/query", json={"question": question, "mode": mode, **more})
        assert response.status_code == 200, response.text
        return response.json()

    def documents(self) -> dict[str, dict]:
        return {d["filename"]: d for d in self.get("/documents")["documents"]}

    def check_citations(self, answer: dict) -> None:
        """Every citation opens: its passage exists, belongs to that document and holds the exact quote."""
        markers = {int(n) for n in re.findall(r"\[(\d+)\]", answer["text"])}
        assert markers == {c["n"] for c in answer["citations"]}
        for citation in answer["citations"]:
            passage = self.get(f"/chunks/{citation['chunk_id']}")
            assert citation["quote"] and citation["quote"] in passage["chunk"]["text"]
            assert passage["chunk"]["document_id"] == citation["document_id"]
            assert passage["document_title"] == citation["document_title"]

    def problems(self) -> list[str]:
        return [*self.services.pipeline.validate(), *self.services.graph.validate()]


def wait(ready, seconds: float = 60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := ready():
            return value
        time.sleep(0.05)
    raise AssertionError("timed out")


def word_file(paragraphs: list[str]) -> bytes:
    document, out = docx.Document(), io.BytesIO()
    document.add_heading("Orchid Robotics", 1)
    for i, paragraph in enumerate(paragraphs):
        document.add_heading(f"Part {i + 1}", 2)  # chunks do not cross headings
        document.add_paragraph(paragraph)
    document.save(out)
    return out.getvalue()


def pdf_file(lines: list[str]) -> bytes:
    out = io.BytesIO()
    page = canvas.Canvas(out)
    for i, line in enumerate(lines):
        page.drawString(72, 760 - 20 * i, line)
    page.save()
    return out.getvalue()


def slides(title: str, body: str) -> bytes:
    deck, out = pptx.Presentation(), io.BytesIO()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text, slide.placeholders[1].text = title, body
    deck.save(out)
    return out.getvalue()


def sheet(rows: list[list[str]]) -> bytes:
    book, out = openpyxl.Workbook(), io.BytesIO()
    for row in rows:
        book.active.append(row)
    book.save(out)
    return out.getvalue()


def everything() -> dict[str, bytes | str]:
    return {
        "orchid.docx": word_file(ORCHID),
        "harbour.pdf": pdf_file(["Harbour Labs is headquartered in Oslo.", "Lena Dahl works for Harbour Labs."]),
        "fjord.pptx": slides("Fjord Mapping", "Fjord Mapping develops DepthView. DepthView uses RustDB."),
        "staff.xlsx": sheet([["Name", "Employer"], ["Omar Haddad", "Harbour Labs"], ["Ines Costa", "Kelp Systems"]]),
        "notes.html": "<html><title>Notes</title><p>Harbour Labs acquired Fjord Mapping in 2022.</p><script>x()</script></html>",
        **OTHERS,
    }


def state(services) -> dict[str, Counter]:
    """All stored knowledge with random document ids replaced by file names, so that two installations can be compared."""
    at = "d.filename, c.ordinal, c.text"
    join = "JOIN chunks c ON c.id=x.chunk_id JOIN documents d ON d.id=c.document_id"
    fact = (
        "s.name, s.type, a.relation, a.raw_predicate, o.name, a.object_literal, a.polarity, a.role, a.valid_from, a.valid_to, "
        "a.status, a.confidence"
    )
    ends = "JOIN entities s ON s.id=a.subject_id LEFT JOIN entities o ON o.id=a.object_id"
    queries = {
        "documents": "SELECT filename, title, media_type, sha256, doc_date, metadata_json, warnings_json FROM documents",
        "chunks": "SELECT d.filename, c.ordinal, c.text, c.page, c.section, c.kind FROM chunks c JOIN documents d ON d.id=c.document_id",
        "keywords": f"SELECT {at}, x.text FROM chunks_fts x {join}",
        "vectors": f"SELECT {at}, x.model, x.vector FROM chunk_vectors x {join}",
        "entities": "SELECT type, name, norm_name, aliases_json FROM entities",
        "mentions": f"SELECT {at}, e.name, x.surface, x.start, x.end, x.confidence FROM mentions x JOIN entities e ON e.id=x.entity_id {join}",
        "assertions": f"SELECT {fact} FROM assertions a {ends}",
        "evidence": f"SELECT {at}, x.quote, x.start, x.confidence, {fact} FROM evidence x JOIN assertions a ON a.id=x.assertion_id {ends} {join}",
        "duplicates": "SELECT a.name, b.name, x.score FROM possible_same_as x JOIN entities a ON a.id=x.a_id JOIN entities b ON b.id=x.b_id",
    }
    with services.db.connect() as con:
        return {name: Counter(tuple(row) for row in con.execute(sql)) for name, sql in queries.items()}


def said(answer: dict) -> tuple:
    """What a reader sees of an answer, without ids."""
    return answer["text"], answer["abstained"], [(c["document_title"], c["quote"]) for c in answer["citations"]]


# ---------- life of a document ----------
def test_lifecycle(tmp_path):
    files = everything()
    with Server(tmp_path / "data") as app:
        jobs = app.upload(files)
        assert [(job["status"], job["error"]) for job in jobs] == [("done", None)] * len(files)
        documents = app.documents()
        assert set(documents) == set(files) and all(d["chunk_count"] for d in documents.values())

        for question in QUESTIONS:
            for mode in MODES:
                app.check_citations(app.ask(question, mode)["answer"])
        ceo = app.ask(QUESTIONS[0])["answer"]
        assert "Mira Solberg" in ceo["text"] and ceo["citations"][0]["document_title"] == documents["orchid.docx"]["title"]
        assert app.ask("Who is the CEO of Zyxomma Holdings?")["answer"]["abstained"]
        for entity in app.get("/entities?limit=500")["entities"]:
            page = app.get(f"/entities/{entity['id']}")
            assert page["mentions"] and all(a["evidence"] for a in page["assertions"])

        # One paragraph changes: same document, only its passages are replaced, and the old fact is gone.
        job = app.upload({"orchid.docx": word_file(ORCHID_EDITED)})[0]
        assert (job["status"], job["document_id"]) == ("done", documents["orchid.docx"]["id"])
        counts = job["detail"]["counts"]
        assert (counts["chunks_added"], counts["chunks_removed"]) == (1, 1) and counts["chunks"] > 1
        assert job["detail"]["cache_hits"]["entities"] == counts["chunks"] - 1
        answer = app.ask(QUESTIONS[0])["answer"]
        app.check_citations(answer)
        assert "Jonas Vik" in answer["text"] and "Mira" not in answer["text"]
        assert not [e for e in app.get("/entities?limit=500")["entities"] if "Mira" in e["name"]]
        assert app.upload({"copy.txt": OTHERS["tideline.txt"]})[0]["status"] == "skipped"

        # Re-index changes nothing and computes nothing.
        before = state(app.services)
        response = app.http.post(f"/documents/{documents['orchid.docx']['id']}/reindex")
        again = app.finished([response.json()["job"]["id"]])[0]
        assert again["status"] == "done" and again["detail"]["counts"]["chunks_added"] == 0
        assert again["detail"]["cache_hits"]["entities"] == again["detail"]["counts"]["chunks"]
        assert state(app.services) == before

        # Delete.
        target = app.documents()["tideline.txt"]
        preview = app.get(f"/documents/{target['id']}/deletion-preview")
        entities = app.get("/meta")["counts"]["entities"]
        assert app.http.delete(f"/documents/{target['id']}").json()["job"]["status"] == "done"
        assert app.get("/meta")["counts"]["entities"] == entities - preview["entities_removed"]
        assert app.http.get(f"/documents/{target['id']}").status_code == 404
        assert "Tideline" not in app.ask(QUESTIONS[2])["answer"]["text"]
        assert app.problems() == []
        kept, replies = state(app.services), [app.ask(q)["answer"] for q in QUESTIONS]

    # Restart: the same knowledge and the same answers, from the saved ones and worked out again.
    with Server(tmp_path / "data") as app:
        assert state(app.services) == kept
        first = [app.ask(q) for q in QUESTIONS]
        assert all(r["answer_cache_hit"] for r in first) and [r["answer"] for r in first] == replies
        assert [app.ask(q, use_cache=False)["answer"] for q in QUESTIONS] == replies


def test_incremental_result_equals_a_fresh_index(tmp_path):
    files = everything()  # built once: office and PDF files hold the time they were written
    final = {**files, "orchid.docx": word_file(ORCHID_EDITED)}
    del final["tideline.txt"]
    with Server(tmp_path / "a") as app:
        app.upload(files)
        app.ask(QUESTIONS[0])
        app.upload({"orchid.docx": final["orchid.docx"]})
        app.http.delete(f"/documents/{app.documents()['tideline.txt']['id']}")
        grown, replies = state(app.services), [said(app.ask(q, m)["answer"]) for q in QUESTIONS for m in MODES]
        rebuilt = app.services.pipeline.rebuild()
        assert all(rebuilt[t][k] == 0 for t in ("entities", "mentions", "assertions") for k in ("inserted", "updated", "deleted"))
    with Server(tmp_path / "b") as app:
        app.upload(dict(reversed(final.items())))  # the order of arrival does not matter either
        fresh = state(app.services)
        for name in grown:
            assert grown[name] == fresh[name], name
        assert [said(app.ask(q, m)["answer"]) for q in QUESTIONS for m in MODES] == replies


# ---------- many things at once ----------
def test_concurrent_ingestion_and_questions(tmp_path):
    def text(i: int, version: int) -> str:
        return f"Firm{i} Systems is headquartered in Oslo.\n\nFirm{i} Systems develops Tool{i}v{version}. Tool{i}v{version} uses RustDB."

    with Server(tmp_path / "data") as app:
        app.upload({"base.txt": ORCHID[0] + " " + ORCHID[1]})

        def work(i: int) -> int:
            asked = 0
            for version in range(2):
                response = app.http.post("/documents", files=[("files", (f"firm{i}.txt", text(i, version)))])
                assert response.status_code == 202, response.text
                for question in (QUESTIONS[0], f"What does Firm{i} Systems develop?", "What are the main themes?"):
                    answer = app.ask(question, MODES[(i + asked) % len(MODES)], use_cache=bool(asked % 2))["answer"]
                    asked += 1
                    if question == QUESTIONS[0]:
                        assert "Mira Solberg" in answer["text"]
                        app.check_citations(answer)
                for path in ("/meta", "/graph", "/communities", "/conflicts", "/documents", "/cache/stats"):
                    app.get(path)
            return asked

        with ThreadPoolExecutor(8) as pool:
            assert list(pool.map(work, range(8))) == [6] * 8
        jobs = app.finished([job["id"] for job in app.get("/jobs")["jobs"]])
        assert {job["status"] for job in jobs} == {"done"} and len(jobs) == 17
        assert app.problems() == []
        grown = state(app.services)
        for i in range(8):
            answer = app.ask(f"What does Firm{i} Systems develop?")["answer"]
            app.check_citations(answer)
            assert f"Tool{i}v1" in answer["text"] and f"Tool{i}v0" not in answer["text"]
    with Server(tmp_path / "fresh") as app:
        app.upload({"base.txt": ORCHID[0] + " " + ORCHID[1], **{f"firm{i}.txt": text(i, 1) for i in range(8)}})
        assert state(app.services) == grown


@pytest.mark.parametrize("mode", ["local", "multi_hop", "global"])
def test_a_document_deleted_in_the_middle_of_a_question(tmp_path, monkeypatch, mode):
    """A commit between any two steps of retrieval mixes two index versions. That must not fail, nor be remembered."""
    question, at, seen = "Who is the CEO of Orchid Robotics?", "", set()
    real = engine._Trace.step

    def step(self, stage):
        seen.add(stage)
        if stage == at:
            with app.services.db.connect() as con:
                found = con.execute("SELECT id FROM documents WHERE filename='orchid.txt'").fetchone()
            if found:
                store = app.services.jobs.store
                job = store.create("delete", "x", "default", document_id=found[0], status="running")
                assert app.services.jobs.run(job).status == "done"
        return real(self, stage)

    monkeypatch.setattr(engine._Trace, "step", step)
    with Server(tmp_path / "data") as app:
        app.upload({**OTHERS, "orchid.txt": "\n\n".join(ORCHID)})
        app.ask(question, mode)
        for stage in sorted(seen):
            at = ""
            app.upload({"orchid.txt": "\n\n".join(ORCHID)})
            assert "Mira Solberg" in json.dumps(app.ask(question, mode))  # also fills what is kept in memory
            at = stage
            app.ask(question.replace("?", " now?"), mode)
            assert "orchid.txt" not in app.documents()
            assert "Mira Solberg" not in json.dumps(app.ask(question.replace("?", " now?"), mode)), stage


# ---------- failures ----------
def test_failed_jobs_leave_the_index_as_it_was(tmp_path, monkeypatch):
    with Server(tmp_path / "data") as app:
        app.upload(everything())
        version = app.get("/meta")["index_version"]
        before, reply = state(app.services), app.ask(QUESTIONS[0])["answer"]

        def unchanged() -> bool:
            assert app.ask(QUESTIONS[0], use_cache=False)["answer"] == reply
            stored = {p.name for p in app.services.pipeline.files.iterdir()}
            assert len(stored) == len(everything()) and app.problems() == []
            return state(app.services) == before and app.get("/meta")["index_version"] == version

        # A file that passes the type check and cannot be read.
        job = app.upload({"harbour.pdf": b"%PDF-1.7\n" + b"garbage " * 50})[0]
        assert job["status"] == "failed" and job["error"] and unchanged()
        # A fault in the last step, after the new rows were written, and one in a slow step before them.
        graph, relations = app.services.graph, app.services.pipeline.extractors.relations
        for owner, name in ((graph, "rebuild"), (relations, "extract")):
            real = getattr(owner, name)

            def fail(*args, _real=real, _name=name, **_):
                if _name == "rebuild":
                    _real(*args)
                raise RuntimeError("fault")

            with monkeypatch.context() as patch:
                patch.setattr(owner, name, fail)
                job = app.upload({"orchid.docx": word_file(ORCHID_EDITED)})[0]
            assert job["status"] == "failed" and "fault" not in job["error"] and unchanged()
        # The next attempt is not affected by the failed ones.
        assert app.upload({"orchid.docx": word_file(ORCHID_EDITED)})[0]["status"] == "done"
        assert "Jonas Vik" in app.ask(QUESTIONS[0])["answer"]["text"]


# ---------- cache ----------
def test_cache_changes_nothing_but_the_time(tmp_path):
    files = everything()
    asked = [(q, m) for q in QUESTIONS for m in MODES]
    with Server(tmp_path / "data") as app:
        app.upload(files)
        cold = [app.ask(q, m) for q, m in asked]
        warm = [app.ask(q, m) for q, m in asked]
        assert not any(r["answer_cache_hit"] for r in cold) and all(r["answer_cache_hit"] for r in warm)
        answers = [r["answer"] for r in cold]
        assert [r["answer"] for r in warm] == answers
        assert [app.ask(q, m, use_cache=False)["answer"] for q, m in asked] == answers
        assert app.http.delete("/cache").status_code == 200
        assert [app.ask(q, m)["answer"] for q, m in asked] == answers
        stored = state(app.services)
    shutil.copytree(tmp_path / "data", tmp_path / "copy", ignore=shutil.ignore_patterns("cache.db*"))
    with Server(tmp_path / "copy", cache_enabled=False) as app:
        again = [app.ask(q, m) for q, m in asked for _ in range(2)]
        assert not any(r["answer_cache_hit"] for r in again)
        assert [r["answer"] for r in again[::2]] == [r["answer"] for r in again[1::2]] == answers
    with Server(tmp_path / "uncached", cache_enabled=False) as app:
        app.upload(files)
        assert state(app.services) == stored


def test_no_stale_answer_after_the_evidence_changes(tmp_path):
    question = "Where is Orchid Robotics headquartered?"
    with Server(tmp_path / "data") as app:
        for city in ("Bergen", "Tromsø", "Bergen"):  # back to an earlier state as well
            app.upload({"a.txt": f"Orchid Robotics is headquartered in {city}."})
            for mode in MODES:
                for _ in range(2):
                    answer = app.ask(question, mode)["answer"]
                    assert answer["abstained"] or city in answer["text"]
                    assert not ({"Bergen", "Tromsø"} - {city}) & set(re.findall(r"\w+", answer["text"]))
            assert city in app.ask(question)["answer"]["text"]
        document = app.documents()["a.txt"]["id"]
        # A second source that disagrees must show up although the first document did not change.
        app.upload({"b.txt": "Orchid Robotics is headquartered in Stavanger."})
        answer = app.ask(question)["answer"]
        assert "Stavanger" in json.dumps(answer, ensure_ascii=False) and "Bergen" in json.dumps(answer, ensure_ascii=False)
        app.http.delete(f"/documents/{document}")
        answer = app.ask(question)["answer"]
        assert "Stavanger" in answer["text"] and "Bergen" not in json.dumps(answer)


# ---------- a model provider ----------
class Model:
    """Stands where api.anthropic.com would and reads its prompts: known names, "X <verb> Y" facts, first matching sentence."""

    NAMES = {"Orchid Robotics": "ORGANIZATION", "Tideline Energy": "ORGANIZATION", "Kelp Systems": "ORGANIZATION",
             "Mira Solberg": "PERSON", "Jonas Vik": "PERSON", "Petal": "PRODUCT", "RustDB": "TECHNOLOGY"}  # fmt: skip
    VERBS = {"develops": "DEVELOPS", "acquired": "ACQUIRED", "uses": "USES"}
    USAGE = {"input_tokens": 200, "cache_read_input_tokens": 50, "cache_creation_input_tokens": 10, "output_tokens": 30}

    def __init__(self):
        self.calls: Counter[str] = Counter()
        self.down = False
        self._lock = threading.Lock()

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.anthropic.com" and request.headers["x-api-key"] == KEY
        if self.down:
            return httpx.Response(401, json={})
        body = json.loads(request.content)
        fields, prompt = body["output_config"]["format"]["schema"]["properties"], body["messages"][0]["content"]
        kind = next(k for k in ("entities", "relations", "statements", "claims") if k in fields)
        if kind == "claims" and "findings" in fields["claims"]["items"]["properties"]:
            kind = "reduce"
        with self._lock:
            self.calls[kind] += 1
        text = json.dumps(getattr(self, kind)(prompt))
        reply = {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "usage": self.USAGE}
        return httpx.Response(200, json=reply)

    @classmethod
    def sentences(cls, prompt: str) -> list[str]:
        return [s for s in re.findall(r"[A-Z][^.\n]*\.", prompt) if any(name in s for name in cls.NAMES)]

    def entities(self, prompt: str) -> dict:
        return {"entities": [{"name": n, "type": t} for n, t in self.NAMES.items() if n in prompt], "aliases": []}

    def relations(self, prompt: str) -> dict:
        found = []
        for sentence in self.sentences(prompt):
            for verb, relation in self.VERBS.items():
                names = [n for part in sentence.partition(f" {verb} ")[::2] for n in self.NAMES if n in part]
                if f" {verb} " in sentence and len(names) == 2:
                    found.append({"source": names[0], "relation": relation, "raw_predicate": verb, "target": names[1], "literal": None,
                                  "quote": sentence, "polarity": "positive", "role": None, "valid_from": None, "valid_to": None})  # fmt: skip
        return {"relations": found}

    def statements(self, prompt: str) -> dict:
        return {"title": "A group", "summary": "Some linked things.", "statements": [1]}

    def claims(self, prompt: str) -> dict:
        evidence, question = prompt.rsplit("Question: ", 1)
        words = set(re.findall(r"\w{4,}", question))
        best = max(
            ((len(words & set(re.findall(r"\w+", s))), label, s) for label, block in re.findall(r"\[(C\d+)\]([^\[]*)", evidence)
             for s in self.sentences(block)), default=None, key=lambda x: x[0],
        )  # fmt: skip
        if best is None:
            return {"answerable": False, "claims": []}
        return {
            "answerable": True,
            "claims": [{"text": best[2], "kind": "explicit", "citations": [{"chunk": best[1], "quote": best[2]}]}],
        }

    def reduce(self, prompt: str) -> dict:
        label, text = re.search(r"\[(P1)\] \(\w+\) (.*)", prompt).groups()
        return {"answerable": True, "claims": [{"text": text, "kind": "explicit", "findings": [label]}]}


@pytest.fixture
def model(monkeypatch):
    fake, real = Model(), httpx.Client
    transport = httpx.MockTransport(fake.handle)

    def client(**kw):
        return (
            real(**{**kw, "transport": transport}) if str(kw["base_url"]).startswith("https://api.anthropic.com") else real(**kw)
        )

    monkeypatch.setattr(llm_client.httpx, "Client", client)
    return fake


def test_model_drives_extraction_and_answers_and_is_not_paid_twice(tmp_path, model):
    def extraction_calls() -> int:
        return model.calls["entities"] + model.calls["relations"]

    with Server(tmp_path / "data", provider="anthropic", ANTHROPIC_API_KEY=KEY) as app:
        assert app.get("/meta")["sends_text_to_cloud"]
        jobs = app.upload({"orchid.docx": word_file(ORCHID), "tideline.txt": OTHERS["tideline.txt"]})
        assert {job["status"] for job in jobs} == {"done"}
        chunks = app.get("/meta")["counts"]["chunks"]
        assert extraction_calls() <= 2 * chunks and model.calls["entities"] == chunks
        facts = {(a["source"], a["relation"], a["target"]) for a in app.get("/graph")["edges"]}
        assert len(facts) == 3
        with app.services.db.connect() as con:
            assert {row[0] for row in con.execute("SELECT extractor FROM mentions UNION SELECT extractor FROM evidence")} == {
                f"anthropic:{app.services.llm.model_for('small')}"
            }

        reply = app.ask("Who acquired Kelp Systems?")
        app.check_citations(reply["answer"])
        assert "Tideline Energy acquired Kelp Systems" in reply["answer"]["text"]
        assert reply["answer"]["generator"].startswith("anthropic:") and len(reply["usage"]) == 1
        themes = app.ask("What are the main themes?", "global")["answer"]
        app.check_citations(themes)
        assert not themes["abstained"] and model.calls["reduce"] == 1

        # Ledger: one row per call, and the tokens and money of those calls.
        usage, calls = app.get("/usage"), model.calls.total()
        assert usage["totals"]["calls"] == calls
        for ours, theirs in {"input_tokens": "input_tokens", "cached_tokens": "cache_read_input_tokens",
                             "cache_write_tokens": "cache_creation_input_tokens", "output_tokens": "output_tokens"}.items():  # fmt: skip
            assert usage["totals"][ours] == calls * Model.USAGE[theirs]
        assert {row["task"]: row["calls"] for row in usage["by_task"]} == {
            "extract_entities": model.calls["entities"], "extract_relations": model.calls["relations"],
            "community_summary": model.calls["statements"], "answer": 1, "global_map": model.calls["claims"] - 1, "global_reduce": 1,
        }  # fmt: skip
        price = CATALOG["models"]["anthropic"][app.services.llm.model_for("medium")]
        expected = (200 * price["input"] + 50 * price["input"] * price["cache_read"] + 10 * price["input"] * price["cache_write"]
                    + 30 * price["output"]) / 1e6  # fmt: skip
        assert reply["usage"][0]["cost_usd"] == pytest.approx(expected)
        assert usage["totals"]["unknown_cost_calls"] == 0

        # Asking again and indexing again cost nothing; the avoided calls are counted.
        spent = model.calls.total()
        assert app.ask("Who acquired Kelp Systems?")["answer_cache_hit"]
        paid = extraction_calls()
        for document in app.documents().values():
            job = app.http.post(f"/documents/{document['id']}/reindex").json()["job"]
            assert app.finished([job["id"]])[0]["status"] == "done"
        stats = app.get("/cache/stats")
        assert model.calls.total() == spent and app.get("/usage")["totals"]["calls"] == spent
        assert stats["entities"]["avoided_llm_calls"] + stats["relations"]["avoided_llm_calls"] == paid
        assert stats["answer"]["avoided_llm_calls"] == 1

        # An edit pays for the changed passage only.
        app.upload({"orchid.docx": word_file(ORCHID_EDITED)})
        assert extraction_calls() - paid <= 2
        # A provider that stops working fails the job and the question with a clear message, and keeps the index.
        before, model.down = state(app.services), True
        job = app.upload({"kelp.md": OTHERS["kelp.md"]})[0]
        assert job["status"] == "failed" and "401" in job["error"] and KEY not in job["error"]
        assert app.http.post("/query", json={"question": "Who develops Petal?"}).status_code == 502
        assert state(app.services) == before
        model.down = False
        assert app.upload({"kelp.md": OTHERS["kelp.md"]})[0]["status"] == "done"


def _services(path: Path):
    return build(Settings(_env_file=None, data_dir=path, model_dir=ROOT / "models", embedder="hashing"))


def _batch(folder: Path, count: int = 6) -> list[Path]:
    folder.mkdir()
    for i in range(count):
        text = f"Firm{i} Labs acquired Firm{i + 1} Labs in 2020. Firm{i} Labs is headquartered in Bergen."
        (folder / f"{i}.txt").write_text(text)
    return sorted(folder.iterdir())


def test_a_batch_ends_with_the_same_graph_as_single_files(tmp_path, monkeypatch):
    monkeypatch.setattr("graphrag.pipeline._GRAPH_SPACING", 1e9)  # never due: only the end of the batch refreshes
    files = _batch(tmp_path / "in")
    single, batch = _services(tmp_path / "a"), _services(tmp_path / "b")
    for path in files:
        assert single.pipeline.ingest_path(path).status == "done"
    for path in files:
        assert batch.pipeline.ingest_path(path, more_to_come=True).status == "done"
    assert batch.pipeline.graph_is_stale() and batch.pipeline.validate()
    batch.pipeline.settle_graph()
    assert not batch.pipeline.graph_is_stale() and not batch.pipeline.validate() and not batch.graph.validate()

    def graph(services):
        groups = frozenset({"default"})
        return (
            {(e.name, e.type, e.mention_count) for e in services.graph.entities(groups).values()},
            {(a.subject, a.relation, a.object, a.status, a.support) for a in services.graph.assertions(groups)},
        )

    assert graph(single) == graph(batch) and graph(batch)[1]


def test_edits_and_deletes_refresh_the_graph_even_inside_a_batch(tmp_path, monkeypatch):
    monkeypatch.setattr("graphrag.pipeline._GRAPH_SPACING", 1e9)
    files = _batch(tmp_path / "in")
    services = _services(tmp_path / "data")
    for path in files:
        services.pipeline.ingest_path(path, more_to_come=True)
    files[0].write_text("Zephyr Labs is headquartered in Oslo.")
    services.pipeline.ingest_path(files[0], more_to_come=True)
    names = {e.name for e in services.graph.entities(frozenset({"default"})).values()}
    assert "Zephyr Labs" in names and "Firm0 Labs" not in names and not services.pipeline.graph_is_stale()


def test_a_batch_cut_off_by_a_crash_is_caught_up_at_the_next_start(tmp_path, monkeypatch):
    monkeypatch.setattr("graphrag.pipeline._GRAPH_SPACING", 1e9)
    services = _services(tmp_path / "data")
    for path in _batch(tmp_path / "in"):
        services.pipeline.ingest_path(path, more_to_come=True)
    assert services.pipeline.graph_is_stale()
    again = _services(tmp_path / "data")
    again.jobs.start()
    wait(lambda: not again.pipeline.graph_is_stale())
    again.jobs.stop()
    assert not again.pipeline.validate() and not again.graph.validate()


def test_two_indexes_of_the_same_files_give_identical_results(tmp_path):
    files = _batch(tmp_path / "in")
    runs = []
    for name in ("a", "b"):
        services = _services(tmp_path / name)
        for path in files:
            services.pipeline.ingest_path(path)
        who = Principal(name="reader", groups=frozenset({"default"}))
        replies = [services.pipeline.query("What do the documents say about Bergen?", who, mode) for mode in MODES]
        runs.append([(r.answer.model_dump(), [c.chunk.id for c in r.retrieval.chunks]) for r in replies])
    assert runs[0] == runs[1]
