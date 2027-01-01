"""Closed ontology (research R3). Bump VERSION on any change: it is part of every extraction cache key."""

from __future__ import annotations

from dataclasses import dataclass

VERSION = "1"

ENTITY_TYPES = ("PERSON", "ORGANIZATION", "LOCATION", "PRODUCT", "TECHNOLOGY", "PROJECT", "EVENT", "WORK", "CONCEPT")
_ANY = frozenset(ENTITY_TYPES)
_ORG, _PER, _LOC = frozenset({"ORGANIZATION"}), frozenset({"PERSON"}), frozenset({"LOCATION"})
_TECH = frozenset({"PRODUCT", "TECHNOLOGY", "PROJECT"})


@dataclass(frozen=True)
class Relation:
    name: str
    source: frozenset[str]
    target: frozenset[str]
    description: str
    functional: bool = False  # one target per source at a time
    inverse_functional: bool = False  # one source per target at a time
    symmetric: bool = False
    literal: bool = False  # the target is a date literal


_R = [
    Relation("WORKS_FOR", _PER, _ORG, "person is employed by organization"),
    Relation("LEADS", _PER, _ORG | _TECH | {"EVENT"}, "person leads, heads, manages or directs it"),
    Relation("HAS_CEO", _ORG, _PER, "organization's chief executive is person", functional=True),
    Relation("FOUNDED", _PER | _ORG, _ORG | _TECH, "source founded or co-founded target"),
    Relation("MEMBER_OF", _PER | _ORG, _ORG, "source is a member of target"),
    Relation("BORN_IN", _PER, _LOC, "person was born in location", functional=True),
    Relation("HEADQUARTERED_IN", _ORG, _LOC, "organization's head office is in location", functional=True),
    Relation("LOCATED_IN", _ANY - _PER, _LOC, "source is located or takes place in location"),
    Relation("PART_OF", _ANY - _PER, _ANY - _PER, "source is a part, component, team or division of target"),
    Relation("SUBSIDIARY_OF", _ORG, _ORG, "source is owned by target", functional=True),
    Relation("ACQUIRED", _ORG, _ORG | _TECH, "source bought target", inverse_functional=True),
    Relation("DEVELOPS", _PER | _ORG, _TECH | {"CONCEPT"}, "source builds, makes or maintains target"),
    Relation("USES", _ANY - _LOC, _TECH | {"CONCEPT"}, "source uses or runs target"),
    Relation("DEPENDS_ON", _TECH | {"CONCEPT"}, _TECH | {"CONCEPT"}, "source requires or is built on target"),
    Relation("AUTHORED", _PER | _ORG, frozenset({"WORK"}), "source wrote target"),
    Relation("PARTICIPATED_IN", _PER | _ORG, frozenset({"EVENT", "PROJECT"}), "source took part in target"),
    Relation("PARTNERS_WITH", _ORG, _ORG, "organizations are partners", symmetric=True),
    Relation("COMPETES_WITH", _ORG | _TECH, _ORG | _TECH, "the two compete", symmetric=True),
    Relation("SUCCEEDED_BY", _ANY, _ANY, "source was replaced or followed by target", functional=True, inverse_functional=True),
    Relation("FOUNDED_ON", _ORG | _TECH, frozenset(), "founding date of source", functional=True, literal=True),
    Relation("BORN_ON", _PER, frozenset(), "birth date of person", functional=True, literal=True),
    Relation("OTHER", _ANY, _ANY, "a stated relationship none of the others covers; raw_predicate holds the verb"),
]
RELATIONS: dict[str, Relation] = {r.name: r for r in _R}


def signature_ok(relation: str, source_type: str, target_type: str | None) -> bool:
    r = RELATIONS.get(relation)
    if r is None or source_type not in r.source:
        return False
    return target_type is None if r.literal else target_type in r.target
