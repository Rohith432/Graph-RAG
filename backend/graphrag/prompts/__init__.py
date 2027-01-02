"""The system prompts: one TOML file per task, loaded once. How to change one: PROMPTS.md.

A file holds `version`, `variables`, `system` and `schema` (JSON). `{{name}}` is replaced by a declared variable, which is a
pure function of the ontology, so the same code always sends the same bytes and a provider can cache them.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Any

from .. import ontology

NAMES = ("entities", "relations", "community_summary", "answer", "global_reduce", "intent", "rewrite", "understand")

_TYPE_HELP = {
    "PERSON": "a named individual",
    "ORGANIZATION": "company, institution, agency, named team or department",
    "LOCATION": "place, region, facility or address",
    "PRODUCT": "named product, application, device or service",
    "TECHNOLOGY": "programming language, database, protocol, framework or method",
    "PROJECT": "named project, programme or initiative",
    "EVENT": "named conference, war, incident or meeting",
    "WORK": "titled book, paper, report, law or treaty",
    "CONCEPT": "named idea, theory or defined term",
}


def _listed(types: frozenset[str]) -> str:
    return "|".join(t for t in ontology.ENTITY_TYPES if t in types)


def _relations() -> str:
    return "\n".join(
        f"- {r.name}: {_listed(r.source)} -> {'date literal' if r.literal else _listed(r.target)}. {r.description}"
        for r in ontology.RELATIONS.values()
    )


_VARIABLES: dict[str, Callable[[], str]] = {
    "entity_types": lambda: "\n".join(f"- {t}: {_TYPE_HELP[t]}" for t in ontology.ENTITY_TYPES),
    "entity_type_enum": lambda: json.dumps(ontology.ENTITY_TYPES),
    "relations": _relations,
    "relation_enum": lambda: json.dumps(list(ontology.RELATIONS)),
}


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    system: str
    schema: dict[str, Any]  # shared by every caller: read only
    sha256: str  # of the text and schema as sent, so a changed ontology counts as a changed prompt

    @property
    def id(self) -> str:
        """For people and records, e.g. 'answer@2'."""
        return f"{self.name}@{self.version}"

    @property
    def key(self) -> str:
        """For cache keys: also differs while a prompt is being edited and its version is not raised yet."""
        return f"{self.id}:{self.sha256[:12]}"


@cache
def load(name: str) -> Prompt:
    if name not in NAMES:
        raise KeyError(f"unknown prompt: {name}")
    raw = tomllib.loads((files(__package__) / f"{name}.toml").read_text(encoding="utf-8"))
    declared = {v: _VARIABLES[v]() for v in raw.pop("variables")}
    used: set[str] = set()

    def render(text: str) -> str:
        def value(m: re.Match[str]) -> str:
            used.add(m[1])
            return declared[m[1]]

        return re.sub(r"\{\{(\w+)\}\}", value, text).strip()

    system, schema = render(raw.pop("system")), json.loads(render(raw.pop("schema")))
    version = raw.pop("version")
    if raw or used != declared.keys() or type(version) is not int:
        raise ValueError(f"prompt file {name}.toml: unknown keys, unused variables or a bad version")
    digest = hashlib.sha256(json.dumps([system, schema], ensure_ascii=False).encode()).hexdigest()
    return Prompt(name, version, system, schema, digest)
