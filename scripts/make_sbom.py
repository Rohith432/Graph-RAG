"""Write docs/sbom.cdx.json (CycloneDX 1.6) from uv.lock, frontend/package-lock.json and the two model artifacts.

.venv/bin/python scripts/make_sbom.py

Standard library only, and only committed files are read, so the same inputs always give the same bytes: there is no
timestamp or serial number. It lists what the lock files name, including packages for other platforms. System programs
(Python, Tesseract, LibreOffice, the container base images) are not listed.
"""

from __future__ import annotations

import base64
import json
import sys
import tomllib
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "sbom.cdx.json"
SPACY_MODEL = "en-core-web-md"


def _sha256(value: str) -> list[dict]:
    return [{"alg": "SHA-256", "content": value.removeprefix("sha256:")}]


def _reachable(packages: dict[str, list[dict]], start: list[dict]) -> set[str]:
    """Names needed by these dependencies, on any platform."""
    found: set[str] = set()
    waiting = list(start)
    while waiting:
        dependency = waiting.pop()
        name = dependency["name"]
        extras = dependency.get("extra", [])
        for package in packages[name]:
            if name not in found:
                waiting += package.get("dependencies", [])
            for extra in extras:
                waiting += package.get("optional-dependencies", {}).get(extra, [])
        found.add(name)
    return found


def python_components(lock: Path) -> list[dict]:
    packages: dict[str, list[dict]] = {}
    for package in tomllib.loads(lock.read_text(encoding="utf-8"))["package"]:
        packages.setdefault(package["name"], []).append(package)
    project = next(p for versions in packages.values() for p in versions if "editable" in p.get("source", {}))
    runtime = _reachable(packages, project["dependencies"])
    components = []
    for name, versions in packages.items():
        for package in versions:
            if package is project or name == SPACY_MODEL:  # the model is listed as a model
                continue
            purl = f"pkg:pypi/{name}@{quote(package['version'])}"
            files = [package["sdist"]] if "sdist" in package else package.get("wheels", [])
            components.append(
                {
                    "type": "library",
                    "bom-ref": purl,
                    "name": name,
                    "version": package["version"],
                    "purl": purl,
                    "scope": "required" if name in runtime else "excluded",  # excluded: development tools only
                    "externalReferences": [
                        {"type": "distribution", "url": f["url"], "hashes": _sha256(f["hash"])} for f in files if "url" in f
                    ],
                }
            )
    return components


def web_components(lock: Path) -> list[dict]:
    components: dict[str, dict] = {}
    for path, package in json.loads(lock.read_text(encoding="utf-8"))["packages"].items():
        if not path:
            continue
        name = package.get("name") or path.split("node_modules/")[-1]
        version = package["version"]
        purl = f"pkg:npm/{quote(name, safe='/')}@{quote(version)}"
        scope = "excluded" if package.get("dev") else "optional" if package.get("optional") else "required"
        algorithm, digest = package["integrity"].split("-", 1)
        component = {
            "type": "library",
            "bom-ref": purl,
            "name": name,
            "version": version,
            "purl": purl,
            "scope": scope,
            "hashes": [{"alg": algorithm.upper().replace("SHA", "SHA-"), "content": base64.b64decode(digest).hex()}],
        }
        if "license" in package:
            component["licenses"] = [{"expression": package["license"]}]
        # One package can be installed at several paths; the widest scope wins.
        if purl not in components or scope == "required":
            components[purl] = component
    return list(components.values())


def model_components(root: Path) -> list[dict]:
    sys.path.insert(0, str(root / "scripts"))
    import fetch_models

    fetched = [
        {
            "type": "machine-learning-model",
            "bom-ref": f"model:{m.name}",
            "name": m.name,
            "description": f"{m.title} Licence as declared by the npm republication it comes from.",
            "licenses": [{"license": {"id": "Apache-2.0"}}],
            "externalReferences": [{"type": "distribution", "url": m.url}],
            "components": [
                {"type": "file", "bom-ref": f"model:{m.name}/{name}", "name": name, "hashes": _sha256(digest)}
                for name, (_, digest) in m.files.items()
            ],
        }
        for m in fetch_models.MODELS.values()
    ]
    locked = next(p for p in tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))["package"] if p["name"] == SPACY_MODEL)
    wheel = locked["wheels"][0]
    spacy = {
        "type": "machine-learning-model",
        "bom-ref": f"model:{SPACY_MODEL}@{locked['version']}",
        "name": SPACY_MODEL,
        "version": locked["version"],
        "description": "spaCy English pipeline used for entity extraction.",
        "scope": "required",
        "hashes": _sha256(wheel["hash"]),
        "externalReferences": [{"type": "distribution", "url": wheel["url"]}],
    }
    return [*fetched, spacy]


def render(root: Path = ROOT) -> str:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    components = [
        *python_components(root / "uv.lock"),
        *web_components(root / "frontend" / "package-lock.json"),
        *model_components(root),
    ]
    document = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {"type": "application", "bom-ref": "app", "name": project["name"], "version": project["version"]}
        },
        "components": sorted(components, key=lambda c: c["bom-ref"]),
    }
    return json.dumps(document, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
