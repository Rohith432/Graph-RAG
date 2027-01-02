"""The proofs that STANDARDS.md and PRIVACY.md point to, where test_security.py and test_chat.py have none.

No network and no key. Tests named *_known_limit pin what is NOT done: when one fails because the limit is gone, update it,
STANDARDS.md and PRIVACY.md together.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import re
import tarfile
import tomllib
from pathlib import Path

import cyclonedx
import jsonschema
import pytest
import referencing
from fastapi.testclient import TestClient
from graphrag.api import create_app, problems
from graphrag.security.principals import Principals
from test_security import VISIBLE, Site

from scripts import export_openapi, fetch_models, make_sbom

ROOT = Path(__file__).resolve().parents[2]
PROBLEM = "application/problem+json"
SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?")


@pytest.fixture
def site(tmp_path):
    (tmp_path / "d").mkdir()
    return Site(tmp_path / "d" / "data")


def project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]


# ---------- OpenAPI ----------
@pytest.fixture(scope="module")
def spec() -> dict:
    return json.loads(export_openapi.TARGET.read_text(encoding="utf-8"))


def test_openapi_file_is_current():
    assert export_openapi.TARGET.read_text(encoding="utf-8") == export_openapi.render(), (
        "docs/openapi.json is out of date; run: .venv/bin/python scripts/export_openapi.py"
    )


def walk(value):
    yield value
    for child in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from walk(child)


def test_openapi_has_3_1_structure(spec):
    """Not a full validation against the published OpenAPI schema, which is not among the locked dependencies."""
    assert re.fullmatch(r"3\.1\.\d+", spec["openapi"])
    assert spec["info"]["title"] and spec["info"]["version"] == project()["version"]
    for node in walk(spec):
        if isinstance(node, dict) and "$ref" in node:
            _, _, kind, name = node["$ref"].split("/")
            assert name in spec["components"][kind], node["$ref"]
    for schema in spec["components"]["schemas"].values():
        jsonschema.Draft202012Validator.check_schema(schema)
    identifiers = []
    for path, operations in spec["paths"].items():
        assert path.startswith("/api/")
        for method, operation in operations.items():
            assert method in {"get", "post", "put", "patch", "delete"} and operation["responses"], path
            identifiers.append(operation["operationId"])
            declared = {p["name"] for p in operation.get("parameters", []) if p["in"] == "path" and p["required"]}
            assert declared == set(re.findall(r"\{(\w+)\}", path)), path
            assert ("security" in operation) == (path != "/api/health"), path
            for status, response in operation["responses"].items():
                if not status.startswith("2"):
                    assert list(response["content"]) == [PROBLEM], (path, status)
    assert len(identifiers) == len(set(identifiers))


# ---------- RFC 9457 ----------
def assert_problem(response, status: int, spec: dict) -> dict:
    assert response.status_code == status and response.headers["content-type"] == PROBLEM, response.text
    body = response.json()
    jsonschema.validate(body, spec["components"]["schemas"]["Problem"])
    assert body["type"] == "about:blank" and body["status"] == status and body["title"]
    return body


def test_rfc9457_errors_from_routes_and_routing(site, spec):
    assert_problem(site.call("a", "GET", "/api/documents/nothing"), 404, spec)
    assert_problem(site.call("a", "GET", "/api/nothing"), 404, spec)
    assert_problem(site.call("a", "GET", "/api/cache/stats"), 403, spec)
    # With the web page mounted, an unknown method is "not found"; without it, routing answers 405.
    site.client = TestClient(create_app(site.services, dist=site.work / "none"), base_url=site.base)
    wrong_method = site.call("a", "PUT", "/api/health")
    assert_problem(wrong_method, 405, spec)
    assert "GET" in wrong_method.headers["allow"]


def test_rfc9457_validation_errors_name_fields_and_repeat_no_input(site, spec):
    body = {"question": "SECRETQ" * 400, "mode": "SECRETQ", "SECRETQ": 1}
    response = site.call("a", "POST", "/api/query", json=body)
    problem = assert_problem(response, 422, spec)
    assert {e["field"] for e in problem["errors"]} == {"question", "mode", "request"} and "SECRETQ" not in response.text
    broken = site.call("a", "POST", "/api/query", content=b"{SECRETQ", headers={"Content-Type": "application/json"})
    assert assert_problem(broken, 422, spec)["errors"] == [{"field": "request", "message": "JSON decode error"}]
    many = site.call("a", "POST", "/api/query", json={f"SECRETQ{i}": i for i in range(100)})
    assert len(assert_problem(many, 422, spec)["errors"]) == 20


def test_rfc9457_errors_from_the_request_guard(site, spec, monkeypatch):
    assert_problem(site.call("a", "GET", "/api/meta", headers={"Host": "evil.test"}), 400, spec)
    assert_problem(site.call(None, "GET", "/api/meta"), 401, spec)
    assert_problem(site.call("a", "DELETE", "/api/conversations", headers={"Origin": "http://evil.test"}), 403, spec)
    assert_problem(site.call("a", "POST", "/api/query", content=b"x" * 70000), 413, spec)
    monkeypatch.setattr(site.services.graph, "entities", None)
    assert_problem(site.call("a", "GET", "/api/meta"), 500, spec)


def test_rfc9457_helper_for_middleware():
    response = problems.response(401, "Missing or invalid token")
    assert response.status_code == 401 and response.media_type == PROBLEM
    assert json.loads(response.body) == {
        "type": "about:blank",
        "title": "Unauthorized",
        "status": 401,
        "detail": "Missing or invalid token",
    }


# ---------- CycloneDX, SemVer ----------
def sbom() -> dict:
    return json.loads(make_sbom.TARGET.read_text(encoding="utf-8"))


def test_sbom_file_is_current():
    assert make_sbom.TARGET.read_text(encoding="utf-8") == make_sbom.render(), (
        "docs/sbom.cdx.json is out of date; run: .venv/bin/python scripts/make_sbom.py"
    )


def test_sbom_matches_the_cyclonedx_1_6_schema():
    """The schema files come with cyclonedx-python-lib, a dependency of pip-audit."""
    folder = Path(cyclonedx.__file__).parent / "schema" / "_res"
    registry = referencing.Registry().with_resources(
        (f"http://cyclonedx.org/schema/{name}", referencing.Resource.from_contents(json.loads((folder / name).read_text())))
        for name in ("spdx.SNAPSHOT.schema.json", "jsf-0.82.SNAPSHOT.schema.json")
    )
    schema = json.loads((folder / "bom-1.6.SNAPSHOT.schema.json").read_text())
    errors = jsonschema.Draft7Validator(schema, registry=registry).iter_errors(sbom())
    assert [e.message[:200] for e in errors] == []


def test_sbom_lists_every_locked_package_and_every_model():
    components = {c["bom-ref"]: c for c in sbom()["components"]}
    locked = tomllib.loads((ROOT / "uv.lock").read_text())["package"]
    for package in locked:
        if "editable" not in package["source"] and package["name"] != make_sbom.SPACY_MODEL:
            assert f"pkg:pypi/{package['name']}@{package['version']}" in components
    web = json.loads((ROOT / "frontend" / "package-lock.json").read_text())["packages"]
    names = {(c["name"], c["version"]) for c in components.values() if c["bom-ref"].startswith("pkg:npm/")}
    assert names == {(p.get("name") or path.split("node_modules/")[-1], p["version"]) for path, p in web.items() if path}
    models = [c for c in components.values() if c["type"] == "machine-learning-model"]
    assert {m["name"] for m in models} == {*(m.name for m in fetch_models.MODELS.values()), make_sbom.SPACY_MODEL}
    for model in fetch_models.MODELS.values():
        files = next(m for m in models if m["name"] == model.name)["components"]
        assert {f["name"]: f["hashes"][0]["content"] for f in files} == {n: d for n, (_, d) in model.files.items()}
    assert all(m.get("hashes") or m.get("components") for m in models)


def test_semver_versions_agree():
    version = project()["version"]
    assert SEMVER.fullmatch(version)
    assert json.loads((ROOT / "frontend" / "package.json").read_text())["version"] == version
    assert f"## [{version}]" in (ROOT / "CHANGELOG.md").read_text()


def test_changelog_uses_the_standard_headings():
    text = (ROOT / "CHANGELOG.md").read_text()
    assert "## [Unreleased]" in text
    assert set(re.findall(r"^### (.+)$", text, re.M)) <= {"Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"}
    for heading in re.findall(r"^## (.+)$", text, re.M):
        assert heading == "[Unreleased]" or re.fullmatch(r"\[[\d.]+\] - \d{4}-\d{2}-\d{2}", heading), heading


# ---------- supply chain (LLM04) ----------
def test_LLM04_every_downloaded_dependency_has_a_hash():
    for package in tomllib.loads((ROOT / "uv.lock").read_text())["package"]:
        if "editable" not in package["source"]:
            files = [*package.get("wheels", []), *([package["sdist"]] if "sdist" in package else [])]
            assert files and all(f["hash"].startswith("sha256:") for f in files), package["name"]
    for path, package in json.loads((ROOT / "frontend" / "package-lock.json").read_text())["packages"].items():
        assert not path or package["integrity"].startswith("sha512-"), path


@pytest.mark.parametrize("model", fetch_models.MODELS.values(), ids=list(fetch_models.MODELS))
def test_LLM04_a_changed_model_download_installs_nothing(tmp_path, monkeypatch, model):
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        for member, _ in model.files.values():
            info = tarfile.TarInfo(member)
            info.size = 5
            tar.addfile(info, io.BytesIO(b"wrong"))

    class Download(io.BytesIO):
        def geturl(self):
            return model.url

    monkeypatch.setattr(fetch_models.urllib.request, "urlopen", lambda *a, **k: Download(archive.getvalue()))
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        fetch_models.fetch(model, tmp_path / "model")
    assert list((tmp_path / "model").iterdir()) == []


@pytest.mark.parametrize("name", fetch_models.MODELS)
def test_LLM04_local_model_files_match_the_pins(name):
    folder = ROOT / "models" / name
    if not folder.is_dir():
        pytest.skip("model not downloaded")
    for file, (_, digest) in fetch_models.MODELS[name].files.items():
        assert hashlib.sha256((folder / file).read_bytes()).hexdigest() == digest


# ---------- consumption limits (LLM06) ----------
def test_LLM06_request_parameters_are_bounded(site):
    for body in ({"question": "x", "top_k": 0}, {"question": "x", "top_k": 51}):
        assert site.call("a", "POST", "/api/query", json=body).status_code == 422
    for path in ("/api/graph?limit=2001", "/api/graph/neighborhood/x?depth=4", "/api/entities?limit=501"):
        assert site.call("a", "GET", path).status_code == 422, path


# ---------- ASVS: sessions, authorisation, configuration, data protection ----------
def test_ASVS_tokens_are_long_random_and_die_with_their_user(site):
    users = Principals(site.services.db)
    first, second = users.add("c", ["default"]), users.add("d", ["default"])
    assert first != second and min(len(first), len(second)) >= 43  # 32 random bytes
    assert users.remove("c")
    assert site.client.get("/api/meta", headers={"X-GraphRAG-Token": first}).status_code == 401


def test_ASVS_no_cookies_and_no_cached_api_replies(site):
    site.put("v1.txt", VISIBLE["v1.txt"])
    replies = [
        site.call(None, "GET", "/"),
        site.call(None, "GET", "/api/meta"),
        site.call("a", "POST", "/api/query", json={"question": "Who works for Acme Corp?"}),
        site.call("a", "GET", "/api/conversations/export"),
        site.call("a", "GET", "/api/documents"),
    ]
    assert not [r for r in replies if "set-cookie" in r.headers]
    assert all(r.headers["cache-control"] == "no-store" for r in replies[1:])


def test_ASVS_administrator_routes_refuse_other_users(site, spec):
    administrative = [
        (method, path)
        for path, operations in spec["paths"].items()
        if path.startswith(("/api/cache", "/api/usage"))
        for method in operations
    ]
    assert len(administrative) >= 4
    for method, path in administrative:
        assert site.call("a", method, path).status_code == 403, path
        assert site.call("admin", method, path).status_code == 200, path


def test_ASVS_no_debug_pages_and_no_files_outside_the_web_page(site):
    assert not site.app.debug and site.app.docs_url is None and site.app.redoc_url is None
    for path in ("/.env", "/.git/config", "/%2e%2e/pyproject.toml", "/..%2f..%2f.env"):
        response = site.call(None, "GET", path)
        assert "GRAPHRAG_" not in response.text and "[project]" not in response.text and "[core]" not in response.text, path
    assert site.call("admin", "TRACE", "/api/meta").status_code in (404, 405)


def test_ASVS_data_is_private_to_the_account(site):
    site.put("v1.txt", VISIBLE["v1.txt"])
    site.ask("a", "Who works for Acme Corp?")
    for path in (site.data, *site.data.rglob("*")):
        assert path.stat().st_mode & 0o077 == 0, path.name


def test_ASVS_a_token_can_be_replaced_and_the_old_one_dies(site):
    users, data = Principals(site.services.db), site.services.settings.data_dir
    first = users.add("c", ["default"])

    def status(token):
        return site.client.get("/api/meta", headers={"X-GraphRAG-Token": token}).status_code

    second = users.rotate("c", data)
    assert second != first and (status(first), status(second)) == (401, 200)
    old_admin = (data / "admin.token").read_text()
    new_admin = users.rotate("local-admin", data)
    assert (status(old_admin), status(new_admin)) == (401, 200) and (data / "admin.token").read_text() == new_admin
    assert users.rotate("nobody", data) is None


def test_ASVS_tokens_do_not_expire_known_limit(site):
    """Nothing ends a token by itself: no expiry, and no sign-out on the server."""
    assert not [path for path in site.app.openapi()["paths"] if "session" in path or "logout" in path]


def test_ASVS_no_cross_origin_grant(site):
    foreign = {"Origin": "http://evil.test"}
    preflight = {**foreign, "Access-Control-Request-Method": "DELETE", "Access-Control-Request-Headers": "x-graphrag-token"}
    replies = [
        site.call(None, "OPTIONS", "/api/conversations", headers=preflight),
        site.call("a", "GET", "/api/meta", headers=foreign),
    ]
    assert replies[0].status_code >= 400
    assert not [name for r in replies for name in r.headers if name.startswith("access-control-")]


def test_ASVS_content_types_known_limit(site):
    page = site.call(None, "GET", "/")
    if page.status_code != 200:
        pytest.skip("web page not built")
    for path in ["/", *re.findall(r'(?:src|href)="(/assets/[^"]+\.(?:js|css))"', page.text)]:
        assert "charset=utf-8" in site.call(None, "GET", path).headers["content-type"], path
    assert site.call(None, "GET", "/icon.svg").headers["content-type"] == "image/svg+xml"


def test_ASVS_replies_leave_out_internal_fields(site):
    document = site.put("v1.txt", VISIBLE["v1.txt"])
    for path in ("/api/documents", f"/api/documents/{document}", "/api/meta", "/api/jobs"):
        text = site.call("a", "GET", path).text
        assert "stored_path" not in text and "token_sha256" not in text, path


def test_ASVS_no_shell_and_no_dynamic_code():
    for source in (ROOT / "backend" / "graphrag").rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                assert not (isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}), source.name
                assert not (isinstance(node.func, ast.Attribute) and node.func.attr in {"system", "popen"}), source.name
                assert not any(k.arg == "shell" for k in node.keywords), source.name


# ---------- privacy: what deletion does and does not reach ----------
def holding(data: Path, needle: bytes) -> set[str]:
    """Database file names that contain the text, without the -wal suffix."""
    return {p.name.removesuffix("-wal") for p in data.glob("*.db*") if needle in p.read_bytes()}


def test_privacy_a_deleted_conversation_leaves_no_text_on_disk(site):
    site.put("v1.txt", VISIBLE["v1.txt"])
    conversation = site.call("a", "POST", "/api/conversations", json={}).json()["id"]
    site.ask("a", "Who works for Acme Corp, canaryqq?", conversation_id=conversation)
    assert {"graphrag.db", "cache.db"} <= holding(site.data, b"canaryqq")
    assert site.call("a", "DELETE", "/api/conversations").json() == {"removed": 1}
    assert holding(site.data, b"canaryqq") == set()


def test_privacy_removing_a_user_removes_their_memory(site):
    assert site.call("a", "POST", "/api/conversations", json={"title": "Old canaryqq"}).status_code == 201
    assert site.call("a", "POST", "/api/memory", json={"text": "my team is canaryqq"}).status_code == 201
    users = Principals(site.services.db)
    users.remove("a")
    with site.services.db.connect() as con:
        for table in ("conversations", "user_facts"):
            assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    site.tokens["a"] = users.add("a", ["default"])
    assert site.get("a", "/api/conversations") == {"conversations": []} and site.get("a", "/api/memory") == {"facts": []}


# ---------- web page ----------
def test_web_page_declares_its_language():
    assert '<html lang="en">' in (ROOT / "frontend" / "index.html").read_text()


def test_web_page_has_a_skip_link_with_a_target():
    app = (ROOT / "frontend" / "src" / "App.tsx").read_text()
    assert 'className="skip"' in app and 'href="#main"' in app and '<main id="main" tabIndex={-1}' in app


def luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_web_text_colours_reach_4_5_to_1_in_both_themes():
    """The main colour pairs of the stylesheet only; not a check of the rendered page."""
    css = (ROOT / "frontend" / "src" / "styles.css").read_text()
    pairs = [(text, back) for text in ("ink", "soft", "pen", "dispute") for back in ("paper", "desk")]
    pairs += [("mark-ink", "mark"), ("pen-ink", "pen"), ("danger-ink", "dispute"), ("dispute", "dispute-wash")]
    for selector in (":root", r':root\[data-theme="dark"\]'):
        block = re.search(rf"^{selector} \{{(.*?)^\}}", css, re.S | re.M)[1]
        colour = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", block))
        for text, back in pairs:
            low, high = sorted((luminance(colour[text]), luminance(colour[back])))
            assert (high + 0.05) / (low + 0.05) >= 4.5, (selector, text, back)


# ---------- the documents themselves ----------
def test_standards_file_cites_only_tests_and_files_that_exist():
    text = (ROOT / "STANDARDS.md").read_text()
    assert "self-assessed" in text.lower() and not re.search(r"\b(compliant|certified)\b", text, re.I)
    for name in re.findall(r"`(test_\w+\.py::\w+)`", text):
        module, test = name.split("::")
        assert f"def {test}(" in (ROOT / "backend" / "tests" / module).read_text(), name
    for path in re.findall(r"`([\w./-]+\.(?:py|ts|tsx|css|md|json))`", text):
        assert (ROOT / path).is_file() or (ROOT / "backend" / "tests" / path).is_file(), path
