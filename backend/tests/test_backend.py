"""Pipeline, jobs, API, security, backup and command line, with stubs for the other modules."""

import io
import json
import logging
import os
import stat
import tarfile
import threading
import time

import pytest
from backend_stubs import stub_services
from fastapi.testclient import TestClient
from graphrag import cli
from graphrag.api import create_app
from graphrag.llm import LLMError
from graphrag.models import Intent, Principal
from graphrag.pipeline import clean_filename
from graphrag.security.backup import backup, restore
from graphrag.security.principals import LOCAL_ADMIN, Principals

A_TEXT = "Alpha uses Beta.\n\nGamma is old."
B_TEXT = "Alpha uses Canary.\n\nAlpha uses Beta."
BASE = "http://127.0.0.1:8000"


@pytest.fixture
def services(tmp_path):
    return stub_services(tmp_path / "data")


def put(services, tmp_path, name, text, group="default"):
    path = tmp_path / name
    path.write_text(text)
    return services.pipeline.ingest_path(path, access_group=group)


def dump(services):
    """Everything derived, without volatile columns."""
    with services.db.connect() as con:
        tables = ("documents", "chunks", "raw_extractions", "entities", "mentions", "assertions", "evidence", "chunk_vectors")
        out = {t: [tuple(r) for r in con.execute(f"SELECT * FROM {t} ORDER BY 1")] for t in tables}
        out["fts"] = [tuple(r) for r in con.execute("SELECT text, chunk_id FROM chunks_fts ORDER BY 2")]
        out["version"] = services.db.index_version()
    return out


def files(services):
    return sorted(p.name for p in services.pipeline.files.iterdir())


def on_disk(services, text):
    return [p.name for p in services.settings.data_dir.rglob("*") if p.is_file() and text.encode() in p.read_bytes()]


# ---------- pipeline ----------
def test_ingest_records_job_detail(services, tmp_path):
    job = put(services, tmp_path, "a.txt", A_TEXT)
    assert (job.status, job.error, job.progress) == ("done", None, 1.0)
    stages = {"validate", "parse", "chunk", "entities", "relations", "embed", "store", "index", "graph"}
    assert set(job.detail["timings_ms"]) == stages
    assert job.detail["counts"] == {
        "chunks": 2, "raw_entities": 3, "raw_relations": 1, "rejected": 0, "chunks_added": 2, "chunks_removed": 0,
    }  # fmt: skip
    assert services.db.index_version() == 1
    assert services.pipeline.validate() == []
    assert stat.S_IMODE(os.stat(services.pipeline.files / files(services)[0]).st_mode) == 0o600


def test_same_content_is_skipped_per_group(services, tmp_path):
    first = put(services, tmp_path, "a.txt", A_TEXT)
    again = put(services, tmp_path, "other.txt", A_TEXT)
    assert (again.status, again.document_id) == ("skipped", first.document_id)
    assert len(files(services)) == 1
    assert services.db.index_version() == 1
    assert put(services, tmp_path, "a.txt", A_TEXT, "hr").status == "done"


def test_replace_keeps_id_and_unchanged_chunks(services, tmp_path):
    first = put(services, tmp_path, "a.txt", A_TEXT)
    before = dump(services)
    second = put(services, tmp_path, "a.txt", "New start.\n\nAlpha uses Beta.")
    assert second.document_id == first.document_id
    counts = second.detail["counts"]
    assert (counts["chunks_added"], counts["chunks_removed"]) == (1, 1)
    assert second.detail["cache_hits"]["entities"] == 1 and second.detail["cache_hits"]["embed"] == 1
    after = dump(services)
    assert len(set(before["fts"]) & set(after["fts"])) == 1
    with services.db.connect() as con:
        assert [r[0] for r in con.execute("SELECT text FROM chunks ORDER BY ordinal")] == ["New start.", "Alpha uses Beta."]
    assert len(files(services)) == 1
    assert on_disk(services, "Gamma") == []
    assert services.pipeline.validate() == []


def test_reindex_uses_cache_and_changes_nothing(services, tmp_path):
    first = put(services, tmp_path, "a.txt", A_TEXT)
    before = dump(services)
    job = services.jobs.run(
        services.jobs.store.create("reindex", "x", "default", document_id=first.document_id, status="running")
    )
    assert job.status == "done"
    assert job.detail["cache_hits"] == {"parse": 1, "entities": 2, "relations": 0, "embed": 2}
    after = dump(services)
    assert {k: v for k, v in after.items() if k not in ("documents", "version")} == {
        k: v for k, v in before.items() if k not in ("documents", "version")
    }


def delete(services, document_id):
    return services.jobs.run(services.jobs.store.create("delete", "x", "default", document_id=document_id, status="running"))


def test_delete_leaves_no_trace(services, tmp_path):
    put(services, tmp_path, "a.txt", A_TEXT)
    clean = {k: v for k, v in dump(services).items() if k != "version"}
    job = put(services, tmp_path, "b.txt", B_TEXT)
    services.pipeline.query("canary", Principal(name="x", groups=frozenset({"default"})))
    assert on_disk(services, "Canary")
    assert delete(services, job.document_id).status == "done"
    assert {k: v for k, v in dump(services).items() if k != "version"} == clean
    assert on_disk(services, "Canary") == [] and on_disk(services, "b.txt") == []
    assert services.cache.stats()["parse"]["entries"] == 1
    assert services.cache.stats()["entities"]["entries"] == 2
    assert delete(services, job.document_id).status == "done"


def test_delete_keeps_cache_of_content_that_remains(services, tmp_path):
    put(services, tmp_path, "a.txt", A_TEXT)
    other = put(services, tmp_path, "a.txt", A_TEXT, "hr")
    delete(services, other.document_id)
    assert services.cache.stats()["parse"]["entries"] == 1
    assert services.cache.stats()["entities"]["entries"] == 2


def test_failure_keeps_previous_state(services, tmp_path, caplog):
    put(services, tmp_path, "a.txt", A_TEXT)
    before, stored = dump(services), files(services)
    services.graph.fail = True
    job = put(services, tmp_path, "a.txt", B_TEXT)
    assert job.status == "failed" and "SECRETTEXT" not in job.error
    services.graph.fail = False
    services.extractors.entities.fail = LLMError("provider says no")
    assert put(services, tmp_path, "a.txt", B_TEXT).error == "provider says no"
    services.extractors.entities.fail = None
    assert dump(services) == before and files(services) == stored
    services.graph.fail = True
    assert delete(services, job.document_id or before["documents"][0][0]).status == "failed"
    assert dump(services) == before and files(services) == stored
    assert "RuntimeError at" in caplog.text and "SECRETTEXT" not in caplog.text


def test_document_deleted_during_processing_stays_deleted(services, tmp_path):
    first = put(services, tmp_path, "a.txt", A_TEXT)
    original = services.extractors.relations.extract

    def extract(text, entities, **title):
        delete(services, first.document_id)
        return original(text, entities, **title)

    services.extractors.relations.extract = extract
    job = put(services, tmp_path, "a.txt", B_TEXT)
    assert job.status == "failed" and "deleted" in job.error
    assert dump(services)["documents"] == [] and files(services) == []
    assert on_disk(services, "Canary") == []


def test_query_cache(services, tmp_path):
    put(services, tmp_path, "a.txt", A_TEXT)
    who, other = (Principal(name="x", groups=frozenset(g)) for g in ({"default"}, {"hr"}))
    first = services.pipeline.query("beta", who)
    assert [s.stage for s in first.trace] == ["understanding", "keyword", "context", "generation", "citations"]
    again = services.pipeline.query("  beta ", who)
    assert again.answer_cache_hit and again.answer == first.answer and services.retriever.calls == 1
    assert not services.pipeline.query("beta", who, use_cache=False).answer_cache_hit
    assert not services.pipeline.query("beta", who, top_k=3).answer_cache_hit
    assert services.pipeline.query("beta", other).answer.abstained
    put(services, tmp_path, "b.txt", B_TEXT)
    assert not services.pipeline.query("beta", who).answer_cache_hit
    services.generator.fail = LLMError("down")
    for _ in range(2):
        with pytest.raises(LLMError):
            services.pipeline.query("gamma", who)


def test_an_intent_from_a_model_is_paid_once(services):
    calls = []

    class Classifier:
        fingerprint = "x"

        def classify(self, message, *, has_history=False):
            calls.append(message)
            return Intent(source="llm" if message == "unsure" else "default", reason="llm")

    services.pipeline.llm, services.pipeline.intents = object(), Classifier()
    for message in ("unsure", "unsure", "failed", "failed"):
        services.pipeline.classify(message)
    assert services.pipeline.classify("unsure", has_history=True) and calls == ["unsure", "failed", "failed", "unsure"]


def test_clean_filename():
    assert clean_filename("../../x\x00\u202e.txt") == "x.txt"
    assert clean_filename("C:\\a\\b.pdf") == "b.pdf"
    assert clean_filename("..") == ".." and clean_filename("/") == "unnamed"
    assert len(clean_filename("é" * 500 + ".docx")) == 200


# ---------- jobs ----------
def wait(services, job_id, *statuses):
    for _ in range(500):
        job = services.jobs.store.get(job_id)
        if job.status in statuses:
            return job
        time.sleep(0.01)
    raise AssertionError(job.status)


def queue(services, text, name="a.txt"):
    return services.jobs.enqueue(services.pipeline.receive(io.BytesIO(text.encode()), name, "x", "default"))


def test_restart_recovers_jobs(services, tmp_path):
    queued, running = queue(services, A_TEXT), queue(services, B_TEXT, "b.txt")
    poison = queue(services, "Poison", "p.txt")
    services.jobs.store.update(running.id, status="running")
    services.jobs.store.update(poison.id, status="running", detail={"attempts": 3})
    (services.pipeline.files / "orphan").write_text("x")
    restarted = stub_services(tmp_path / "data")
    assert restarted.pipeline.sweep_files() == 1
    restarted.jobs.start()
    try:
        assert wait(restarted, queued.id, "done") and wait(restarted, running.id, "done")
        assert restarted.jobs.store.get(poison.id).status == "failed"
    finally:
        restarted.jobs.stop()


def test_shutdown_returns_job_to_queue(services):
    entered, release = threading.Event(), threading.Event()
    original = services.extractors.entities.extract

    def slow(text, **title):
        entered.set()
        release.wait(5)
        return original(text, **title)

    services.extractors.entities.extract = slow
    job = queue(services, A_TEXT)
    services.jobs.start()
    assert entered.wait(5)
    threading.Timer(0.1, release.set).start()
    services.jobs.stop()
    assert not services.jobs._thread.is_alive()
    assert services.jobs.store.get(job.id).status == "queued"
    services.jobs.start()
    assert wait(services, job.id, "done")
    services.jobs.stop()


# ---------- API ----------
@pytest.fixture
def site(services, tmp_path):
    """Clients for the admin (default), user A (default) and user B (default, hr). Only B may see the canary."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<p>page</p>")
    (dist / "app.js").write_text("1")
    (tmp_path / "secret.txt").write_text("outside")
    put(services, tmp_path, "a.txt", A_TEXT)
    hidden = put(services, tmp_path, "b.txt", B_TEXT, "hr")
    principals = Principals(services.db)
    tokens = {
        "admin": principals.ensure_local_admin(services.settings.data_dir),
        "a": principals.add("a", ["default"]),
        "b": principals.add("b", ["default", "hr"]),
    }
    app = create_app(services, dist)
    with TestClient(app, base_url=BASE) as client:

        def call(who, method, path, **kwargs):
            headers = {"X-GraphRAG-Token": tokens[who]} if who else {}
            return client.request(method, path, headers=headers | kwargs.pop("headers", {}), **kwargs)

        call.hidden, call.services, call.tokens, call.app = hidden.document_id, services, tokens, app
        yield call


def upload(site, who, *named, group="default"):
    return site(who, "POST", "/api/documents", files=[("files", (n, t)) for n, t in named], data={"access_group": group})


ROUTES = [
    ("GET", "/api/meta"), ("POST", "/api/documents"), ("GET", "/api/documents"), ("GET", "/api/documents/x"),
    ("GET", "/api/documents/x/deletion-preview"), ("DELETE", "/api/documents/x"), ("POST", "/api/documents/x/reindex"),
    ("GET", "/api/jobs"), ("GET", "/api/graph"), ("GET", "/api/graph/neighborhood/x"), ("GET", "/api/entities"),
    ("GET", "/api/entities/x"), ("GET", "/api/assertions/x"), ("GET", "/api/conflicts"), ("GET", "/api/communities"),
    ("GET", "/api/chunks/x"), ("POST", "/api/query"), ("GET", "/api/cache/stats"), ("GET", "/api/cache/entries"),
    ("DELETE", "/api/cache"), ("GET", "/api/usage"), ("GET", "/api/openapi.json"), ("GET", "/api/nothing"),
    ("GET", "/api/conversations"), ("POST", "/api/conversations"), ("DELETE", "/api/conversations"),
    ("GET", "/api/conversations/export"), ("GET", "/api/conversations/x"), ("PATCH", "/api/conversations/x"),
    ("DELETE", "/api/conversations/x"), ("GET", "/api/memory"), ("POST", "/api/memory"), ("DELETE", "/api/memory/x"),
]  # fmt: skip


def test_every_route_needs_a_token(site):
    spec = site("admin", "GET", "/api/openapi.json").json()["paths"]
    declared = {(m.upper(), p) for p, methods in spec.items() for m in methods if p != "/api/health"}
    tested = {(m, p.replace("/x", "/{}")) for m, p in ROUTES}
    import re

    assert {(m, re.sub(r"\{\w+\}", "{}", p)) for m, p in declared} <= tested
    for method, path in ROUTES:
        assert site(None, method, path).status_code == 401, path
        assert site(None, method, path, headers={"X-GraphRAG-Token": "wrong"}).status_code == 401, path
    assert site(None, "GET", "/api/health").json()["status"] == "ok"
    assert site(None, "GET", "/%61pi/meta").status_code == 401


def test_host_and_origin(site):
    for host in ("evil.test", "127.0.0.1", "127.0.0.1:9999", "evil.test:8000", "127.0.0.1:8000.evil.test", ""):
        for path in ("/", "/api/health", "/api/meta"):
            assert site("admin", "GET", path, headers={"Host": host}).status_code == 400, host
    assert site("admin", "GET", "/api/meta", headers={"Host": "LOCALHOST:8000"}).status_code == 200
    before = dump(site.services)
    doc = before["documents"][0][0]
    for origin in ("http://evil.test", "null", "https://127.0.0.1:8000", "http://127.0.0.1:5173", ""):
        bad = {"Origin": origin}
        assert site("admin", "DELETE", f"/api/documents/{doc}", headers=bad).status_code == 403
        assert site("admin", "POST", "/api/documents", files={"files": ("c.txt", "C")}, headers=bad).status_code == 403
    assert dump(site.services) == before and not site.services.jobs.store.list(frozenset({"default"}), active=True)
    good = {"Origin": "http://localhost:8000"}
    assert site("admin", "POST", "/api/query", json={"question": "beta"}, headers=good).status_code == 200


def test_headers_and_page(site):
    page = site(None, "GET", "/")
    assert page.text == "<p>page</p>"
    assert page.headers["content-security-policy"].startswith("default-src 'self'; img-src 'self' data:")
    assert "unsafe" not in page.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY" and page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "access-control-allow-origin" not in site("admin", "GET", "/api/meta", headers={"Origin": BASE}).headers
    assert site("admin", "GET", "/api/meta").headers["cache-control"] == "no-store"
    assert "x-frame-options" in site(None, "GET", "/api/meta").headers
    assert site(None, "GET", "/graph/some/page").text == "<p>page</p>"
    assert site(None, "GET", "/app.js").text == "1" and site(None, "GET", "/missing.js").status_code == 404
    assert "outside" not in site(None, "GET", "/%2e%2e/secret.txt").text
    missing = site("admin", "GET", "/api/nothing")
    assert missing.status_code == 404 and missing.json()["detail"] == "Not found"


def test_upload_and_jobs(site):
    response = upload(site, "a", ("c.txt", "Delta uses Alpha."), ("bad.exe", "MZ"))
    assert response.status_code == 202
    good, bad = response.json()["jobs"]
    assert good["status"] in ("queued", "running") and "principal" not in good and "access_group" not in good
    assert (bad["status"], bad["error"]) == ("failed", "Unsupported file type")
    done = wait(site.services, good["id"], "done")
    listed = {j["id"]: j for j in site("a", "GET", "/api/jobs").json()["jobs"]}
    assert listed[good["id"]]["document_id"] == done.document_id
    assert site("a", "GET", "/api/jobs?active=true").json() == {"jobs": []}
    assert len(files(site.services)) == 3
    assert upload(site, "a", ("bad.exe", "MZ")).status_code == 415
    assert upload(site, "a", ("x.txt", "X"), group="hr").status_code == 403
    assert upload(site, "a", *[(f"{i}.txt", f"{i}") for i in range(21)]).status_code == 422
    assert site("a", "POST", "/api/documents").status_code == 422
    assert upload(site, "a", ("../../x.txt", "Traversal")).json()["jobs"][0]["filename"] == "x.txt"


def test_size_limits(site):
    assert upload(site, "a", ("big.txt", b"x" * (1024 * 1024 + 1))).status_code == 413
    assert not [f for f in files(site.services) if f.endswith(".part")]

    def endless():
        while True:
            endless.sent += 65536
            yield b"x" * 65536

    endless.sent = 0
    too_big = site("a", "POST", "/api/query", content=b"x" * 70000)
    assert too_big.status_code == 413 and too_big.json()["detail"] == "The request is too large"
    assert site("a", "POST", "/api/query", headers={"Content-Length": "-5"}, content=b"").status_code in (400, 413)


def test_streamed_body_without_length_is_cut_off(site):
    """Chunked upload: the guard must stop reading at the limit."""
    import anyio

    async def run(path, content_type):
        read, sent = 0, []

        async def receive():
            nonlocal read
            read += 65536
            return {"type": "http.request", "body": b"x" * 65536, "more_body": True}

        async def send(message):
            sent.append(message)

        headers = [
            (b"host", b"127.0.0.1:8000"),
            (b"x-graphrag-token", site.tokens["a"].encode()),
            (b"content-type", content_type),
        ]
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": path}
        scope |= {"raw_path": path.encode(), "query_string": b"", "headers": headers, "scheme": "http"}
        await site.app(scope, receive, send)
        return read, sent[0]["status"]

    read, status = anyio.run(run, "/api/query", b"application/json")
    assert status == 413 and read <= 64 * 1024 + 65536
    read, status = anyio.run(run, "/api/documents", b"multipart/form-data; boundary=q")
    assert status in (400, 413) and read <= 21 * 1024 * 1024 + 65536


def test_documents(site):
    rows = site("b", "GET", "/api/documents").json()["documents"]
    assert {r["filename"] for r in rows} == {"a.txt", "b.txt"}
    row = next(r for r in rows if r["filename"] == "a.txt")
    assert (row["chunk_count"], row["entity_count"], row["assertion_count"]) == (2, 3, 1)
    assert row["warnings"] == [] and row["metadata"] == {} and "sha256" not in row and "stored_path" not in row
    assert site("b", "GET", "/api/documents?q=b.t").json()["documents"][0]["filename"] == "b.txt"
    assert site("b", "GET", "/api/documents?q=%25").json()["documents"] == []
    detail = site("a", "GET", f"/api/documents/{row['id']}").json()
    assert detail["document"]["id"] == row["id"] and [c["ordinal"] for c in detail["chunks"]] == [0, 1]
    preview = f"/api/documents/{row['id']}/deletion-preview"
    assert site("a", "GET", preview).json() == {
        "entities_removed": 3, "entities_kept": 0, "assertions_removed": 1, "assertions_kept": 0,
    }  # fmt: skip
    assert site("b", "GET", preview).json() == {
        "entities_removed": 1, "entities_kept": 2, "assertions_removed": 0, "assertions_kept": 1,
    }  # fmt: skip
    job = site("a", "POST", f"/api/documents/{row['id']}/reindex")
    assert job.status_code == 202 and wait(site.services, job.json()["job"]["id"], "done")
    assert site("a", "DELETE", f"/api/documents/{row['id']}").json()["job"]["status"] == "done"
    assert site("a", "GET", f"/api/documents/{row['id']}").status_code == 404


def test_group_isolation_on_every_endpoint(site):
    graph = site("b", "GET", "/api/graph").json()
    canary = next(n["id"] for n in graph["nodes"] if n["name"] == "Canary")
    alpha = next(n["id"] for n in graph["nodes"] if n["name"] == "Alpha")
    edge = next(e["id"] for e in graph["edges"] if e["target"] == canary)
    chunk = site("b", "GET", f"/api/documents/{site.hidden}").json()["chunks"][0]["id"]
    hidden = [
        ("GET", f"/api/documents/{site.hidden}"), ("GET", f"/api/documents/{site.hidden}/deletion-preview"),
        ("DELETE", f"/api/documents/{site.hidden}"), ("POST", f"/api/documents/{site.hidden}/reindex"),
        ("GET", f"/api/graph/neighborhood/{canary}"), ("GET", f"/api/entities/{canary}"), ("GET", f"/api/assertions/{edge}"),
        ("GET", f"/api/chunks/{chunk}"),
    ]  # fmt: skip
    for method, path in hidden:
        for who in ("a", "admin"):
            assert site(who, method, path).status_code == 404, path
    question = {"question": "what uses canary"}
    assert "Canary" in site("b", "POST", "/api/query", json=question).text
    visible = [
        "/api/documents", "/api/jobs", "/api/graph", f"/api/graph/neighborhood/{alpha}", "/api/entities", f"/api/entities/{alpha}",
        "/api/conflicts", "/api/communities", "/api/meta",
    ]  # fmt: skip
    for path in visible:
        response = site("a", "GET", path)
        assert response.status_code == 200, path
        assert not any(s in response.text for s in ("Canary", canary, edge, site.hidden, "b.txt")), path
    assert "Canary" not in json.dumps(site("a", "POST", "/api/query", json=question).json()["answer"])
    counts = {who: site(who, "GET", "/api/meta").json()["counts"] for who in "ab"}
    assert counts["a"] == {"documents": 1, "chunks": 2, "entities": 3, "assertions": 1, "conflicts": 0}
    assert counts["b"] == {"documents": 2, "chunks": 4, "entities": 4, "assertions": 2, "conflicts": 0}
    for who, count in (("a", 1), ("b", 2)):
        assert site(who, "GET", f"/api/entities/{alpha}").json()["entity"]["document_count"] == count
    for path in hidden[:1] + hidden[4:]:
        assert site("b", *path).status_code == 200, path
    Principals(site.services.db).add("b", ["default"])  # revocation applies to the next request
    assert site("b", "GET", f"/api/documents/{site.hidden}").status_code == 404
    assert "Canary" not in json.dumps(site("b", "POST", "/api/query", json=question).json()["answer"])


def test_graph_filters(site):
    full = site("b", "GET", "/api/graph").json()
    assert len(full["nodes"]) == 4 and len(full["edges"]) == 2 and not full["truncated"]
    assert set(full["edges"][0]) == {"id", "source", "target", "relation", "confidence", "support", "status"}
    small = site("b", "GET", "/api/graph?limit=1").json()
    assert len(small["nodes"]) == 1 and small["truncated"] and small["edges"] == []
    assert site("b", "GET", "/api/graph?types=PERSON").json()["nodes"] == []
    assert len(site("b", "GET", "/api/graph?relations=USES,OTHER").json()["nodes"]) == 3
    assert len(site("b", "GET", "/api/graph?community=c0").json()["nodes"]) == 4
    assert site("b", "GET", "/api/graph?community=nope").json()["nodes"] == []


def test_query_validation_and_errors(site, caplog):
    bad = [
        {},
        {"question": "  "},
        {"question": "SECRETQ" * 400},
        {"question": "x", "mode": "SECRETQ"},
        {"question": "x", "extra": 1},
    ]
    for body in bad:
        response = site("a", "POST", "/api/query", json=body)
        assert response.status_code == 422 and isinstance(response.json()["detail"], str)
        assert "SECRETQ" not in response.text
    site.services.generator.fail = LLMError("openai request failed: HTTP 401.")
    response = site("a", "POST", "/api/query", json={"question": "beta"})
    assert (response.status_code, response.json()["detail"]) == (502, "openai request failed: HTTP 401.")
    site.services.generator.fail = RuntimeError("SECRETTEXT")
    response = site("a", "POST", "/api/query", json={"question": "SECRETQ"})
    assert (response.status_code, response.json()["detail"]) == (500, "Internal error")
    assert "x-frame-options" in response.headers
    assert "RuntimeError at" in caplog.text and "SECRET" not in caplog.text


def test_cache_usage_meta_and_audit(site, caplog):
    caplog.set_level(logging.DEBUG)
    body = {"question": "what about canary"}
    assert not site("b", "POST", "/api/query", json=body).json()["answer_cache_hit"]
    assert site("b", "POST", "/api/query", json=body).json()["answer_cache_hit"]
    assert site("b", "GET", "/api/cache/entries").status_code == 403
    assert site("b", "DELETE", "/api/cache").status_code == 403
    entries = site("admin", "GET", "/api/cache/entries?stage=answer").json()["entries"]
    assert len(entries) == 1 and "value" not in entries[0]
    assert site("admin", "DELETE", "/api/cache?stage=answer").json() == {"removed": 1}
    assert {"totals", "by_task", "by_model", "recent"} <= set(site("admin", "GET", "/api/usage").json())
    assert all(site("b", "GET", p).status_code == 403 for p in ("/api/usage", "/api/cache/stats"))
    meta = site("admin", "GET", "/api/meta").json()
    assert meta["principal"] == {"name": LOCAL_ADMIN, "groups": ["default"], "is_admin": True}
    assert meta["sends_text_to_cloud"] is False and len(meta["relations"]) == 22
    with site.services.db.connect() as con:
        log = [tuple(r) for r in con.execute("SELECT * FROM audit_log")]
    assert {r[3] for r in log} == {"query", "cache.clear"}
    for needle in ("anary", "b.txt", *site.tokens.values()):
        assert needle not in json.dumps(log) and needle not in caplog.text


# ---------- principals, backup, command line ----------
def test_principals(services):
    principals = Principals(services.db)
    data = services.settings.data_dir
    token = principals.ensure_local_admin(data)
    assert stat.S_IMODE(os.stat(data / "admin.token").st_mode) == 0o600
    assert principals.ensure_local_admin(data) == token and token.encode() not in services.settings.db_path.read_bytes()
    assert principals.authenticate(token).is_admin and principals.authenticate("") is None
    principals.add(LOCAL_ADMIN, ["default", "hr"])
    principals.ensure_local_admin(data)
    assert principals.get(LOCAL_ADMIN).groups == {"default", "hr"} and principals.get(LOCAL_ADMIN).is_admin
    other = principals.add("bob", ["hr"])
    assert principals.add("bob", ["x"]) is None and principals.authenticate(other).groups == {"x"}
    assert principals.remove("bob") and principals.authenticate(other) is None
    for bad in (
        lambda: principals.add("a b", ["x"]),
        lambda: principals.add("c", ["a|b"]),
        lambda: principals.remove(LOCAL_ADMIN),
    ):
        with pytest.raises(ValueError):
            bad()


def test_backup_round_trip(services, tmp_path):
    put(services, tmp_path, "a.txt", A_TEXT)
    put(services, tmp_path, "b.txt", B_TEXT, "hr")
    before, stored = dump(services), files(services)
    target = tmp_path / "b.tar"
    assert backup(services.settings, services.db, target) == 2
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    with pytest.raises(ValueError, match="exists"):
        backup(services.settings, services.db, target)
    with pytest.raises(ValueError, match="--replace"):
        restore(services.settings, target)
    put(services, tmp_path, "c.txt", "Later.")
    services.cache.close()
    assert restore(services.settings, target, replace=True) == 2
    fresh = stub_services(services.settings.data_dir)
    assert dump(fresh) == before and files(fresh) == stored and fresh.pipeline.validate() == []
    elsewhere = stub_services(tmp_path / "other").settings.model_copy(update={"data_dir": tmp_path / "empty"})
    assert restore(elsewhere, target) == 2


def test_restore_rejects_bad_archives(services, tmp_path):
    put(services, tmp_path, "a.txt", A_TEXT)
    good = tmp_path / "good.tar"
    backup(services.settings, services.db, good)
    with tarfile.open(good) as tar:
        members = [(m, tar.extractfile(m).read()) for m in tar.getmembers()]

    def rewrite(name, change):
        path = tmp_path / name
        with tarfile.open(path, "w") as tar:
            for member, data in change([(tarfile.TarInfo(m.name), d) for m, d in members]):
                member.size = len(data) if member.isreg() else 0
                tar.addfile(member, io.BytesIO(data))
        return path

    def link(items):
        info = tarfile.TarInfo(items[1][0].name)
        info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
        return [items[0], (info, b""), *items[2:]]

    manifest = json.dumps({"graphrag.db": "0", "../evil": "0"}).encode()
    bad = [
        rewrite("extra.tar", lambda i: [*i, (tarfile.TarInfo("../evil"), b"x")]),
        rewrite("manifest.tar", lambda i: [(i[0][0], manifest), *i[1:], (tarfile.TarInfo("../evil"), b"x")]),
        rewrite("link.tar", link),
        rewrite("short.tar", lambda i: i[:-1]),
        rewrite("changed.tar", lambda i: [*i[:-1], (i[-1][0], b"changed")]),
        rewrite("empty.tar", lambda i: []),
    ]
    (tmp_path / "junk.tar").write_bytes(b"junk" * 500)
    before = dump(services)
    for path in [*bad, tmp_path / "junk.tar"]:
        with pytest.raises(ValueError):
            restore(services.settings, path, replace=True)
    assert dump(services) == before and not (tmp_path / "evil").exists() and not (tmp_path / "data" / "evil").exists()


def test_cli(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GRAPHRAG_DATA_DIR", str(data))
    monkeypatch.setattr(cli, "_services", lambda settings: stub_services(settings.data_dir))
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.txt").write_text(A_TEXT)
    (tmp_path / "docs" / "b.exe").write_text("x")
    assert cli.main(["ingest", str(tmp_path / "docs")]) == 1
    out = capsys.readouterr().out
    assert "a.txt: done" in out and "b.exe: Unsupported file type" in out
    assert cli.main(["ask", "beta"]) == 0 and '[1] a.txt: "Alpha uses Beta."' in capsys.readouterr().out
    assert cli.main(["user", "add", "bob", "--groups", "hr,x"]) == 0
    token = capsys.readouterr().out.split(": ")[1].strip()
    assert cli.main(["user", "list"]) == 0
    listed = capsys.readouterr().out
    assert "bob\thr,x" in listed and token not in listed
    assert cli.main(["user", "remove", "bob"]) == 0 and cli.main(["user", "remove", "bob"]) == 1
    assert cli.main(["backup", "b.tar"]) == 0 and cli.main(["restore", "b.tar"]) == 1
    assert cli.main(["restore", "b.tar", "--replace"]) == 0
    assert cli.main(["validate"]) == 0 and cli.main(["stats"]) == 0 and cli.main(["rebuild"]) == 0
    with cli.exclusive(data):
        assert cli.main(["rebuild"]) == 1
    capsys.readouterr()
    monkeypatch.setenv("GRAPHRAG_HOST", "192.168.0.5")
    assert cli.main(["serve"]) == 1 and "local use only" in capsys.readouterr().err
    if not any(os.path.exists(marker) for marker in ("/.dockerenv", "/run/.containerenv")):
        assert cli.main(["serve", "--container"]) == 1 and "inside a container" in capsys.readouterr().err
    monkeypatch.setenv("GRAPHRAG_PORT", "sk-canary")
    assert cli.main(["stats"]) == 1 and "sk-canary" not in capsys.readouterr().err
