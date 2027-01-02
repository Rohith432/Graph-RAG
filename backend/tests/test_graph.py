"""Knowledge graph: resolution, rebuild, permissions, conflicts, projection, communities. No network, no models."""

from __future__ import annotations

import hashlib
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import networkx as nx
import numpy as np
import pytest
from graphrag.db import Database, bump_index_version
from graphrag.graph import communities as com
from graphrag.graph.facts import Fact, Statement, clean_interval, combine_confidence, judge, merge_qualifiers, split_by_validity
from graphrag.graph.projection import Projection
from graphrag.graph.resolution import normalise, resolve
from graphrag.graph.store import SqliteGraphStore
from graphrag.models import LLMResult, Usage
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

A, B, AB = frozenset({"a"}), frozenset({"b"}), frozenset({"a", "b"})
TYPES = {
    "Acme": "ORGANIZATION", "Acme Turbines": "ORGANIZATION", "Acme Turbines One": "PRODUCT", "Acme Inc.": "ORGANIZATION", "Globex": "ORGANIZATION", "Initech": "ORGANIZATION",
    "Ada Lovelace": "PERSON", "Lovelace": "PERSON", "Mary Lovelace": "PERSON", "Bob Stone": "PERSON", "Stone": "PERSON",
    "Berlin": "LOCATION", "Germany": "LOCATION", "Paris": "LOCATION",
    "Atlas": "PRODUCT", "Natural Language Processing": "TECHNOLOGY", "NLP": "TECHNOLOGY", "Northern Light Project": "TECHNOLOGY",
}  # fmt: skip


class StubEmbedder:
    name, dim, semantic = "stub", 8, True

    def __init__(self):
        self.texts: list[str] = []

    def embed(self, texts):
        self.texts += texts
        out = [np.frombuffer(hashlib.sha256(t.casefold()[:4].encode()).digest()[:8], dtype=np.int8) for t in texts]
        out = np.array(out, dtype=np.float32).reshape(-1, 8)
        return out / np.linalg.norm(out, axis=1, keepdims=True)


class StubCache:
    def __init__(self):
        self.data, self.deps = {}, {}

    def get_or_compute(self, stage, key, compute, *, scope="", deps=(), ttl=None):
        k = json.dumps([stage, scope, key], sort_keys=True)
        if k in self.data:
            return json.loads(self.data[k]), True
        value = compute()
        self.data[k], self.deps[k] = json.dumps(value), set(deps)
        return value, False


def rel(source, relation, target=None, *, polarity="positive", confidence=0.6, predicate=None, **kw):
    return {"source": source, "relation": relation, "target": target, "polarity": polarity, "confidence": confidence,
            "raw_predicate": predicate or relation.lower(), **kw}  # fmt: skip


class World:
    """Documents given as relations and names; the text and the raw extractions are generated from them."""

    def __init__(self, path: Path, **kw):
        self.db = Database(path / "g.db")
        self.cache, self.embedder = StubCache(), StubEmbedder()
        self.store = SqliteGraphStore(self.db, self.embedder, self.cache, **kw)

    def put(self, doc, items, group="a", sha=None, aliases=(), types=None, rebuild=True):
        types = {**TYPES, **(types or {})}
        text, entities, relations = "", [], []

        def mention(name):
            nonlocal text
            entities.append(
                {"name": name, "type": types[name], "start": len(text), "end": len(text) + len(name), "confidence": 0.8}
            )
            text += name

        for item in items:
            start = len(text)
            if isinstance(item, str):
                mention(item)
            else:
                mention(item["source"])
                text += f" {item['raw_predicate']} "
                if item["target"]:
                    mention(item["target"])
                else:
                    text += item["literal"]
                target_type = types.get(item["target"])
                relations.append({**item, "source_type": types[item["source"]], "target_type": target_type, "quote": text[start:],
                                  "start": start, "end": len(text)})  # fmt: skip
            text += ". "
        stated = []
        for name, alias in aliases:
            quote = f"{name} ({alias})"
            stated.append({"name": name, "alias": alias, "quote": quote})
            mention(name)
            text += " ("
            mention(alias)
            text += "). "
        digest = sha or hashlib.sha256(f"{doc}{text}".encode()).hexdigest()
        with self.db.write() as con:
            con.execute("DELETE FROM documents WHERE id=?", (doc,))
            con.execute(
                "INSERT INTO documents(id,filename,title,media_type,sha256,size_bytes,access_group,created_at,updated_at) "
                "VALUES(?,?,?,'text/plain',?,1,?,'t','t')",
                (doc, doc, f"Title {doc}", digest, group),
            )
            con.execute(
                "INSERT INTO chunks(id,document_id,ordinal,text,sha256,page) VALUES(?,?,0,?,?,1)", (f"{doc}#0", doc, text, digest)
            )
            con.execute(
                "INSERT INTO raw_extractions VALUES(?,?,?)",
                (
                    f"{doc}#0",
                    json.dumps({"entities": entities, "aliases": stated, "extractor": "x", "rejected": 0}),
                    json.dumps({"relations": relations, "extractor": "x", "rejected": 0}),
                ),
            )
            return self._finish(con, {doc}) if rebuild else None

    def _finish(self, con, touched):
        result = self.store.rebuild(con, touched)
        bump_index_version(con)
        return result

    def delete(self, doc):
        with self.db.write() as con:
            con.execute("DELETE FROM documents WHERE id=?", (doc,))
            return self._finish(con, {doc})

    def rebuild(self):
        with self.db.write() as con:
            return self._finish(con, None)

    def tables(self):
        with self.db.connect() as con:
            return {
                t: sorted((tuple(r) for r in con.execute(f"SELECT * FROM {t}")), key=repr)
                for t in ("entities", "mentions", "assertions", "evidence", "possible_same_as", "merge_log")
            }

    def view(self, groups):
        """What a reader sees, without ids."""
        g = self.store
        return {
            "entities": sorted(
                (e.type, e.name, e.aliases, e.mention_count, e.document_count, e.degree) for e in g.entities(groups).values()
            ),
            "assertions": sorted(map(content, g.assertions(groups)), key=repr),
            "conflicts": sorted(((c.kind, sorted(map(content, c.assertions), key=repr)) for c in g.conflicts(groups)), key=repr),
            "communities": sorted(
                (c.level, c.size, sorted(g.entity(e, groups).name for e in c.entity_ids)) for c in g.communities(groups)
            ),
        }

    def one(self, name, groups=AB):
        (found,) = [e for e in self.store.entities(groups).values() if name in (e.name, *e.aliases)]
        return found


def content(a):
    evidence = sorted((e.document_id, e.quote) for e in a.evidence)
    return (a.subject, a.relation, a.object, a.polarity, a.status, a.confidence, a.support, a.raw_predicate, a.role, a.valid_from,
            a.valid_to, evidence)  # fmt: skip


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# ---------- resolution ----------
def names_of(resolution):
    return sorted((e.type, e.name, *e.aliases) for e in resolution.entities.values())


@pytest.mark.parametrize(
    ("a", "b", "type_", "same"),
    [
        ("Acme, Inc.", "ACME", "ORGANIZATION", True),
        ("Acme Pvt. Ltd.", "acme", "ORGANIZATION", True),
        ("Dr. Ada Lovelace", "Ada Lovelace", "PERSON", True),
        ("J. K. Rowling", "J.K. Rowling", "PERSON", True),
        ("U.S.A.", "USA", "LOCATION", True),
        ("Ｎｏｄｅ.js", "Node js", "TECHNOLOGY", True),
        ("C++", "C#", "TECHNOLOGY", False),
        ("C++", "C", "TECHNOLOGY", False),
        ("GPT-4.1", "GPT-41", "PRODUCT", False),
    ],
)
def test_normalise(a, b, type_, same):
    assert (normalise(a, type_) == normalise(b, type_)) is same


def test_normalise_never_empty():
    assert normalise("???", "CONCEPT") and normalise("Inc.", "ORGANIZATION") and normalise("Dr.", "PERSON")


def test_confusable_types_take_the_majority_and_person_stays_apart_from_location():
    r = resolve([("d", "Atlas", "PRODUCT"), ("d", "Atlas", "PRODUCT"), ("e", "Atlas", "PROJECT")])
    assert names_of(r) == [("PRODUCT", "Atlas")]
    r = resolve([("d", "Paris", "PERSON"), ("d", "Paris", "LOCATION")])
    assert len(r.entities) == 2


def test_surname_merges_only_inside_a_document_with_one_candidate():
    r = resolve([("d", "John Smith", "PERSON"), ("d", "Smith", "PERSON"), ("e", "Smith", "PERSON")])
    assert r.entity_id("d", "Smith", "PERSON") == r.entity_id("d", "John Smith", "PERSON")
    assert r.entity_id("e", "Smith", "PERSON") != r.entity_id("d", "Smith", "PERSON")
    assert [x.reason for x in r.links] == ["short form with no single certain match"]
    conflicted = resolve([("d", "John Smith", "PERSON"), ("d", "Smith", "PERSON"), ("e", "Jane Smith", "PERSON")])
    assert len(conflicted.entities) == 3 and len(conflicted.links) == 2


def test_acronym_rules():
    full, short = ("d", "Natural Language Processing", "TECHNOLOGY"), ("d", "NLP", "TECHNOLOGY")
    assert len(resolve([full, short]).entities) == 1
    assert len(resolve([full, ("e", "NLP", "TECHNOLOGY")]).entities) == 2
    assert len(resolve([full, short, ("e", "Northern Light Project", "TECHNOLOGY")]).entities) == 3
    other_type = resolve([full, ("d", "NLP", "ORGANIZATION")])
    assert len(other_type.entities) == 2 and len(other_type.links) == 1


def test_stated_alias_is_global_when_unique_and_local_when_ambiguous():
    full, other = "Natural Language Processing", "Neuro Linguistic Programming"
    mentions = [("d", full, "TECHNOLOGY"), ("d", "NLP", "TECHNOLOGY"), ("e", "NLP", "TECHNOLOGY")]
    r = resolve(mentions, [("d", full, "NLP")])
    assert names_of(r) == [("TECHNOLOGY", full, "NLP")]
    r = resolve([*mentions, ("f", other, "TECHNOLOGY"), ("f", "NLP", "TECHNOLOGY")], [("d", full, "NLP"), ("f", other, "NLP")])
    ids = {d: r.entity_id(d, "NLP", "TECHNOLOGY") for d in "def"}
    assert len(set(ids.values())) == 3
    assert ids["d"] == r.entity_id("d", full, "TECHNOLOGY") and ids["f"] == r.entity_id("f", other, "TECHNOLOGY")
    assert len(r.links) == 2


def test_spelling_vetoes_and_links():
    def count(a, b, type_="TECHNOLOGY"):
        r = resolve([("d", a, type_), ("e", b, type_)])
        return len(r.entities), len(r.links)

    assert count("large language model", "large language models") == (1, 0)
    assert count("NodeJS", "Node.js") == (1, 0)
    assert count("Atlas Platform 2", "Atlas Platform 3") == (2, 0)
    assert count("University of North Carolina Press", "University of South Carolina Press", "ORGANIZATION")[0] == 2
    assert count("John Smith", "Jane Smith", "PERSON") == (2, 0)
    assert count("John Smith", "John A. Smith", "PERSON") == (2, 1)
    assert count("Katherine Johnson", "Katharine Johnson", "PERSON")[0] == 2


def test_no_transitive_chain_through_spelling():
    one, two, three = "large language model", "large language models", "largelanguage models"
    r = resolve([("d", w, "TECHNOLOGY") for w in (one, two, three, three, three)])
    ids = [r.entity_id("d", w, "TECHNOLOGY") for w in (one, two, three)]
    assert ids[1] == ids[2] != ids[0]  # `one` only resembles `two`, which is not the representative
    assert len(resolve([("d", w, "TECHNOLOGY") for w in (one, two)]).entities) == 1
    assert any({x.a_id, x.b_id} == {ids[0], ids[2]} for x in r.links)


def test_exact_strategy_ignores_rules():
    mentions = [
        ("d", "John Smith", "PERSON"),
        ("d", "Smith", "PERSON"),
        ("d", "Acme Inc", "ORGANIZATION"),
        ("d", "Acme", "ORGANIZATION"),
    ]
    r = resolve(mentions, [("d", "Acme", "Smith")], "exact")
    assert len(r.entities) == 3 and not r.links and not r.merges
    with pytest.raises(ValueError):
        resolve([], strategy="other")


def test_short_form_of_a_short_form_follows_to_the_full_name():
    mentions = [("d", n, "PERSON") for n in ("Bob Stone", "Stone", "Lovelace")]
    r = resolve(mentions, [("d", "Stone", "Lovelace")])
    assert names_of(r) == [("PERSON", "Bob Stone", "Lovelace", "Stone")]
    circle = [("d", n, "PERSON") for n in ("Ash", "Birch", "Cedar")]
    assert len(resolve(circle, [("d", "Ash", "Birch"), ("d", "Birch", "Cedar"), ("d", "Cedar", "Ash")]).entities) == 3


def test_head_word_of_an_organisation():
    org = "ORGANIZATION"

    def same(*names, extra=(), type_=org, at=None):
        mentions = [("d", n, t) for n, t in zip(names, (org, type_), strict=True)] + list(extra)
        seen = {m: (0, i) for i, m in enumerate(mentions)} if at is None else at
        r = resolve(mentions, first_seen=seen)
        return r.entity_id("d", names[0], org) == r.entity_id("d", names[1], type_)

    assert same("Acme Turbines", "Acme")
    assert not same("Acme", "Acme Turbines")  # the short name came first
    assert not same("Acme Turbines", "Acme", at={})
    assert not same("Acme Turbines", "Acme", type_="PRODUCT")
    assert not same("Acme Research", "Acme")
    assert not same("Acme Turbines", "Acme", extra=[("e", "Acme Analytics", org)])
    assert not same("Acme Turbines", "Acme", extra=[("e", "Acme One", "PRODUCT")])
    assert not same("Acme Turbines", "Acme", extra=[("e", "Acme", org), ("e", "Acme Turbines", org)])
    elsewhere = [("d", "Acme Turbines", org), ("d", "Acme", org), ("e", "Acme", org)]
    r = resolve(elsewhere, first_seen={m: (0, i) for i, m in enumerate(elsewhere)})
    assert r.entity_id("e", "Acme", org) != r.entity_id("d", "Acme", org) and len(r.links) == 1


mention_lists = st.lists(st.tuples(st.sampled_from("def"), st.sampled_from(sorted(TYPES))), max_size=25)
alias_lists = st.lists(
    st.tuples(st.sampled_from("def"), st.sampled_from(sorted(TYPES)), st.sampled_from(sorted(TYPES))), max_size=4
)


@settings(max_examples=150, deadline=None)
@given(mention_lists, alias_lists, st.randoms(use_true_random=False))
@example([("d", "Bob Stone"), ("d", "Lovelace"), ("d", "Stone")], [("d", "Stone", "Lovelace")], random.Random(0))
def test_resolution_does_not_depend_on_order(mentions, aliases, rnd):
    mentions = [(d, n, TYPES[n]) for d, n in mentions]
    first_seen = {(d, n, t): (0, i) for i, (d, n, t) in reversed(list(enumerate(mentions)))}
    shuffled, shuffled_aliases = mentions[:], aliases[:]
    rnd.shuffle(shuffled)
    rnd.shuffle(shuffled_aliases)
    one, two = resolve(mentions, aliases, first_seen=first_seen), resolve(shuffled, shuffled_aliases, first_seen=first_seen)
    assert (one.entities, one.links, one.merges) == (two.entities, two.links, two.merges)
    assert {one.entity_id(*m) for m in mentions} == set(one.entities)  # every entity mentioned, every mention resolved


# ---------- relationships ----------
def fact(id_, value, relation="HEADQUARTERED_IN", subject="s", **kw):
    return Fact(id_, subject, relation, value, None, kw.pop("polarity", "positive"), **kw)


def statuses(*facts, locations=()):
    conflicts = judge(list(facts), lambda e: e in locations)
    return [f.status for f in facts], [c.kind for c in conflicts]


def test_functional_conflict_and_supersession():
    ceo = {"relation": "HAS_CEO"}
    assert statuses(fact("1", "x"), fact("2", "y")) == (["disputed"] * 2, ["functional"])
    assert statuses(fact("1", "x", valid_from="2010", **ceo), fact("2", "y", valid_from="2018", **ceo)) == (
        ["superseded", "active"],
        [],
    )
    spans = {"valid_from": "2010", "valid_to": "2015"}
    assert statuses(fact("1", "x", **spans, **ceo), fact("2", "y", valid_from="2015", **ceo)) == (["superseded", "active"], [])
    assert statuses(fact("1", "x", **spans, **ceo), fact("2", "y", valid_from="2013", **ceo)) == (
        ["disputed"] * 2,
        ["functional"],
    )
    assert statuses(fact("1", "x", role="former CEO", **ceo), fact("2", "y", **ceo)) == (["superseded", "active"], [])
    assert statuses(fact("1", "x", valid_from="2010", **ceo), fact("2", "y", **ceo)) == (["disputed"] * 2, ["functional"])
    both_former = [fact(i, i, raw_predicate="former CEO of", **ceo) for i in "12"]
    assert statuses(*both_former) == (["active"] * 2, [])


def test_birth_place_is_never_superseded():
    a, b = (fact(i, i, "BORN_IN", valid_from=f"19{i}0") for i in "12")
    assert statuses(a, b) == (["disputed"] * 2, ["functional"])


def test_inverse_functional_polarity_other_and_literals():
    assert statuses(fact("1", "t", "ACQUIRED", "p"), fact("2", "t", "ACQUIRED", "q"))[1] == ["inverse_functional"]
    assert statuses(fact("1", "t", "USES"), fact("2", "t", "USES", polarity="negative")) == (["disputed"] * 2, ["polarity"])
    assert statuses(fact("1", "t", "OTHER"), fact("2", "t", "OTHER", polarity="negative")) == (["active"] * 2, [])
    founded = [Fact(str(i), "s", "FOUNDED_ON", None, v, "positive") for i, v in enumerate(("2010", "2010-05", "2011"))]
    assert statuses(*founded[:2])[1] == []
    assert statuses(*founded[1:])[1] == ["functional"]


def test_location_containment_is_not_a_conflict():
    facts = [
        fact("1", "berlin"),
        fact("2", "germany"),
        fact("3", "land", "PART_OF", "berlin"),
        fact("4", "germany", "LOCATED_IN", "land"),
    ]
    assert statuses(*facts, locations={"berlin", "land", "germany"})[1] == []
    assert statuses(*facts, locations={"berlin"})[1] == ["functional"]


def test_confidence_counts_each_file_once():
    assert combine_confidence([("x", 0.5), ("x", 0.5), ("x", 0.4)]) == (0.5, 1)
    assert combine_confidence([("x", 0.5), ("y", 0.5)]) == (0.75, 2)
    assert combine_confidence([(str(i), 0.9) for i in range(9)]) == (0.99, 9)


def test_validity_groups():
    def s(start, end):
        return Statement("h", 0.5, "p", None, start, end)

    sizes = lambda rel_, *x: sorted(len(g) for _, g in split_by_validity(rel_, x))  # noqa: E731
    assert sizes("HAS_CEO", s("2001", "2004"), s("2010", "2012"), s(None, None)) == [1, 1, 1]
    assert sizes("HAS_CEO", s("2001", "2004"), s("2003", None), s("2010", None), s(None, None)) == [4]
    assert sizes("WORKS_FOR", s("2001", "2004"), s("2010", "2012")) == [2]
    assert sizes("BORN_IN", s("2001", "2004"), s("2010", "2012")) == [2]
    assert merge_qualifiers([s("2010", None), s(None, "2012")])[2:] == ("2010", "2012")
    assert merge_qualifiers([s("2010", "2012"), s("2001", "2004")])[2:] == ("2001", "2004")


def test_unusable_dates_are_ignored(world):
    assert clean_interval("2005", "2001") == (None, None)
    assert clean_interval("2001-05", "2001") == ("2001-05", "2001")
    assert clean_interval("soon", "2001") == (None, "2001")
    for doc in "xy":
        world.put(doc, [rel("Acme", "HAS_CEO", "Ada Lovelace", valid_from="2005", valid_to="2001")])
    (a,) = world.store.assertions(A)
    assert (a.valid_from, a.valid_to, a.support) == (None, None, 2)


# ---------- store ----------
def test_duplicates_add_evidence_and_symmetric_relations_are_sorted(world):
    world.put("d1", [rel("Acme Inc.", "PARTNERS_WITH", "Globex"), rel("Globex", "PARTNERS_WITH", "Acme")])
    world.put("d2", [rel("Globex", "PARTNERS_WITH", "Acme")], group="b")
    (a,) = world.store.assertions(AB)
    assert a.subject_id < a.object_id and len(a.evidence) == 3 and a.support == 2
    assert a.confidence == pytest.approx(1 - 0.4**2)
    assert world.store.assertions(A)[0].confidence == 0.6
    assert world.store.validate() == []


def test_different_verbs_under_other_stay_apart(world):
    world.put("d", [rel("Acme", "OTHER", "Globex", predicate="sued"), rel("Acme", "OTHER", "Globex", predicate="praised")])
    assert sorted(a.raw_predicate for a in world.store.assertions(A)) == ["praised", "sued"]


def test_separate_terms_in_office(world):
    world.put("d1", [rel("Acme", "HAS_CEO", "Bob Stone", valid_from="2001", valid_to="2004")])
    world.put("d2", [rel("Acme", "HAS_CEO", "Bob Stone", valid_from="2010")])
    world.put("d3", [rel("Acme", "HAS_CEO", "Ada Lovelace", valid_from="2005", valid_to="2009")])
    found = {(a.object, a.valid_from): a.status for a in world.store.assertions(A)}
    assert found == {("Bob Stone", "2001"): "superseded", ("Ada Lovelace", "2005"): "superseded", ("Bob Stone", "2010"): "active"}
    assert world.store.conflicts(A) == []


def test_minimal_diff_and_disappearing_entities(world):
    world.put("d1", [rel("Acme", "USES", "Atlas")])
    world.put("d2", [rel("Globex", "HEADQUARTERED_IN", "Berlin")])
    again = world.rebuild()
    assert all(
        again[t][k] == 0 for t in ("entities", "mentions", "assertions", "evidence") for k in ("inserted", "updated", "deleted")
    )
    result = world.delete("d2")
    assert result["entities"]["deleted"] == 2 and result["entities"]["inserted"] == 0
    assert {e.name for e in world.store.entities(AB).values()} == {"Acme", "Atlas"}


def test_ungrounded_raw_items_are_dropped(world):
    world.put("d", [rel("Acme", "USES", "Atlas")], rebuild=False)
    with world.db.write() as con:
        raw = json.loads(con.execute("SELECT relations_json FROM raw_extractions").fetchone()[0])
        good = raw["relations"][0]
        raw["relations"] += [{**good, "quote": "invented"}, {**good, "target": "Globex"}, {**good, "relation": "MADE_UP"}]
        con.execute("UPDATE raw_extractions SET relations_json=?", (json.dumps(raw),))
        assert world._finish(con, None)["dropped"] == {"mentions": 0, "relations": 3}
    assert len(world.store.assertions(A)) == 1


def test_validate_reports_damage(world):
    world.put("d", [rel("Acme", "USES", "Atlas")])
    with world.db.write() as con:
        con.execute("UPDATE evidence SET quote='zzz'")
        con.execute("INSERT INTO entities VALUES('ghost','PERSON','G','g','[]')")
    problems = " ".join(world.store.validate())
    assert "quote is not the chunk text" in problems and "ghost: entity without a mention" in problems and "zzz" not in problems


people, orgs, places = ("Ada Lovelace", "Lovelace", "Mary Lovelace", "Bob Stone", "Stone"), ("Acme", "Acme Inc.", "Globex"), ("Berlin", "Germany", "Paris")  # fmt: skip
years = st.sampled_from([None, "2001", "2005", "2009-03"])
shared = {"polarity": st.sampled_from(["positive", "positive", "negative"]), "confidence": st.sampled_from([0.5, 0.7])}


def relations_strategy(dated_functional: bool):
    dates = {"valid_from": years, "valid_to": years, "role": st.sampled_from([None, "former CEO", "CTO"])}
    return st.one_of(
        st.builds(
            rel,
            st.sampled_from(orgs),
            st.just("HAS_CEO"),
            st.sampled_from(people),
            **shared,
            **(dates if dated_functional else {}),
        ),
        st.builds(rel, st.sampled_from(people), st.just("WORKS_FOR"), st.sampled_from(orgs), **shared, **dates),
        st.builds(rel, st.sampled_from(orgs), st.just("HEADQUARTERED_IN"), st.sampled_from(places), **shared),
        st.builds(rel, st.sampled_from(places), st.just("LOCATED_IN"), st.sampled_from(places), **shared),
        st.builds(rel, st.sampled_from(orgs), st.just("PARTNERS_WITH"), st.sampled_from(orgs), **shared),
        st.builds(
            rel, st.sampled_from(orgs), st.just("FOUNDED_ON"), st.none(), literal=st.sampled_from(["1999", "2001"]), **shared
        ),
    )


def documents(dated_functional=True):
    return st.lists(st.one_of(st.sampled_from(sorted(TYPES)), relations_strategy(dated_functional)), max_size=6)


pairs_of_names = st.lists(
    st.sampled_from([("Natural Language Processing", "NLP"), ("Northern Light Project", "NLP"), ("Globex", "Atlas")]), max_size=2
)
steps = st.lists(
    st.tuples(
        st.sampled_from(["put", "put", "delete"]), st.sampled_from("wxyz"), documents(), pairs_of_names, st.sampled_from("ab")
    ),
    min_size=1,
    max_size=6,
)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
@given(steps)
def test_incremental_equals_full_rebuild(sequence):
    with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
        incremental, fresh = World(Path(one)), World(Path(two))
        final = {}
        for action, doc, items, aliases, group in sequence:
            if action == "put":
                incremental.put(doc, items, group, aliases=aliases)
                final[doc] = (items, group, aliases)
            else:
                incremental.delete(doc)
                final.pop(doc, None)
        for doc, (items, group, aliases) in sorted(final.items(), reverse=True):
            fresh.put(doc, items, group, aliases=aliases, rebuild=False)
        fresh.rebuild()
        assert incremental.tables() == fresh.tables()
        assert incremental.view(AB) == fresh.view(AB)
        assert incremental.store.validate() == []
        if len({group for _, group, _ in final.values()}) < 2:
            # The stored status and confidence are those of a reader of the whole group.
            stored = {r[0]: (r[10], r[11]) for r in incremental.tables()["assertions"]}
            assert stored == {a.id: (a.status, a.confidence) for a in incremental.store.assertions(AB)}


# ---------- permissions ----------
def test_two_groups_do_not_leak(world):
    world.put("pub", [rel("Acme", "HAS_CEO", "Ada Lovelace", role="CEO"), rel("Acme", "USES", "Atlas")])
    before = world.view(A)
    world.put(
        "sec",
        [
            rel("Acme Inc.", "HAS_CEO", "Bob Stone"),
            rel("Acme Inc.", "HAS_CEO", "Ada Lovelace", role="acting", valid_from="2001", confidence=0.9),
            rel("Globex", "ACQUIRED", "Acme Inc."),
        ],
        group="b",
    )
    assert world.view(A) == before
    assert world.one("Acme", A).aliases == [] and "Acme" in world.one("Acme Inc.", AB).aliases
    assert [a.status for a in world.store.assertions(A)] == ["active", "active"] and world.store.conflicts(A) == []
    assert [c.kind for c in world.store.conflicts(AB)] == ["functional"]
    secret = world.one("Bob Stone", AB).id
    store = world.store
    assert store.entity(secret, A) is None and store.mentions(secret, A) == [] and store.possible_same_as(secret, A) == []
    assert store.assertions(A, entity_ids={secret}) == [] and store.neighborhood(secret, A)["nodes"] == []
    assert store.search_entities("stone", A) == [] and store.search_entities("inc", A) == []
    hidden = {a.id for a in store.assertions(AB)} - {a.id for a in store.assertions(A)}
    assert hidden and store.assertions(A, ids=hidden) == []
    world.embedder.texts.clear()
    store.entity_vectors(A)
    seen = [
        store.neighborhood(world.one("Acme", A).id, A, depth=3),
        [c.model_dump() for c in store.communities(A)],
        world.view(A),
    ]
    seen += [world.embedder.texts, store.mentions(world.one("Acme", A).id, A), store.projection(A).chunk_ids]
    text = json.dumps(seen)
    assert not any(word in text for word in ("Stone", "Globex", "Inc.", "sec", "acting", "2001"))
    nobody = frozenset()
    assert store.entities(nobody) == {} and store.assertions(nobody) == [] and store.communities(nobody) == []
    assert store.projection(nobody).chunk_ids == []


def everything(store, groups):
    """All a reader can get, with ids."""
    projection = store.projection(groups)
    entities = store.entities(groups)
    seeds = {e: 1.0 for e in sorted(entities)[:1]}
    return {
        "entities": entities,
        "mentions": {e: store.mentions(e, groups) for e in entities},
        "same_as": {e: store.possible_same_as(e, groups) for e in entities},
        "assertions": {a.id: a for a in store.assertions(groups)},
        "conflicts": store.conflicts(groups),
        "communities": store.communities(groups),
        "projection": (
            projection.entity_ids,
            projection.chunk_ids,
            {e: (projection.neighbors(e), projection.entity_chunks(e)) for e in entities},
            projection.ppr(seeds, {}, 0.5),
        ),
        "neighborhood": {e: store.neighborhood(e, groups, depth=2) for e in entities},
    }


corpora = st.lists(
    st.tuples(
        documents(),
        pairs_of_names,
        st.sampled_from("abc"),
        # Extractors disagree about a type, so the majority depends on which documents are counted.
        st.fixed_dictionaries({}, optional={"Atlas": st.just("ORGANIZATION"), "NLP": st.just("CONCEPT")}),
    ),
    min_size=2,
    max_size=7,
)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
@given(corpora, st.sampled_from([A, B, AB]), st.randoms(use_true_random=False))
def test_hidden_documents_change_nothing_visible(corpus, groups, rnd):
    """A reader gets exactly what a database without the other groups' documents gives, ids included."""
    with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
        mixed, alone = World(Path(one)), World(Path(two))
        docs = [(f"d{i}", items, group, aliases, types) for i, (items, aliases, group, types) in enumerate(corpus)]
        for doc, items, group, aliases, types in docs:
            if group in groups:
                alone.put(doc, items, group, aliases=aliases, types=types, rebuild=False)
        alone.rebuild()
        expected = everything(alone.store, groups)
        for doc, items, group, aliases, types in rnd.sample(docs, len(docs)):
            mixed.put(doc, items, group, aliases=aliases, types=types, rebuild=False)
        mixed.rebuild()
        assert everything(mixed.store, groups) == expected
        assert mixed.store.validate() == []
        for doc, _, group, _, _ in docs:
            if group not in groups:
                mixed.delete(doc)
                assert everything(mixed.store, groups) == expected


def test_a_hidden_alias_type_or_date_does_not_reach_another_group(world):
    """The three ways a hidden document used to matter, and what a reader of both groups sees instead."""
    nlp, full = "NLP", "Natural Language Processing"
    world.put("a0", [nlp])
    world.put("a1", [full, "Atlas", rel("Acme", "HAS_CEO", "Bob Stone", valid_from="2001", valid_to="2004")])
    before = everything(world.store, A)
    world.put(
        "b1",
        ["Atlas", "Atlas", rel("Acme", "HAS_CEO", "Bob Stone", valid_from="2010")],
        group="b",
        aliases=[(full, nlp)],
        types={"Atlas": "ORGANIZATION"},
    )
    assert everything(world.store, A) == before
    both = world.store.entities(AB).values()
    # The mention of NLP in each group stays with the entity its own group chose.
    assert sorted((e.name, e.aliases, e.mention_count) for e in both if e.type == "TECHNOLOGY") == [
        (nlp, [], 1),
        (full, [nlp], 3),  # one in a1, two in b1
    ]
    assert sorted(e.type for e in both if e.name == "Atlas") == ["ORGANIZATION", "PRODUCT"]
    # One term in each group: only the reader of both sees two.
    assert [(a.valid_from, a.valid_to) for a in world.store.assertions(A)] == [("2001", "2004")]
    assert [(a.valid_from, a.valid_to) for a in world.store.assertions(B)] == [("2010", None)]
    terms = world.store.assertions(AB)
    assert sorted((a.valid_from, a.valid_to, a.status, [e.document_id for e in a.evidence]) for a in terms) == [
        ("2001", "2004", "active", ["a1"]),
        ("2010", None, "active", ["b1"]),
    ]
    assert all(e.assertion_id == a.id for a in terms for e in a.evidence)
    assert world.store.assertions(AB, ids={terms[0].id}) == [terms[0]]


def test_the_same_fact_in_two_groups_is_one_assertion(world):
    world.put("a1", [rel("Acme", "USES", "Atlas"), rel("Acme", "HAS_CEO", "Bob Stone", valid_from="2001")])
    world.put("b1", [rel("Acme", "USES", "Atlas"), rel("Acme", "HAS_CEO", "Bob Stone")], group="b")
    seen = [{a.id: a.support for a in world.store.assertions(groups)} for groups in (A, B, AB)]
    assert seen[0].keys() == seen[1].keys() == seen[2].keys()
    assert [set(s.values()) for s in seen] == [{1}, {1}, {2}]


def test_hidden_suggestions_stay_hidden(world):
    """Both groups see both names; only group b has the document that makes them a candidate pair."""
    world.embedder.semantic = False
    world.put("a1", ["Ada Lovelace"])
    world.put("a2", ["Lovelace"])
    acme, full = "Acme", "Acme Turbines"
    world.put("a3", [full])
    world.put("a4", [acme])
    world.put("b1", [full, acme], group="b")
    world.put("b2", [acme], group="b")
    first, second = world.one("Lovelace", A).id, world.one(acme, A).id
    assert [x["entity"].name for x in world.store.possible_same_as(first, A)] == ["Ada Lovelace"]
    assert world.store.possible_same_as(second, A) == []
    assert [x["entity"].name for x in world.store.possible_same_as(second, B)] == [full]
    assert [x["entity"].name for x in world.store.possible_same_as(second, AB)] == [full]


def test_a_database_of_older_rules_is_derived_again_when_opened(world):
    world.put("a1", ["NLP"])
    world.put("a2", [rel("Acme", "USES", "Natural Language Processing")])
    world.put("b1", [], group="b", aliases=[("Natural Language Processing", "NLP")])
    expected, version = world.tables(), world.db.index_version()
    with world.db.write() as con:  # the tables and the kind of content that version 1 wrote
        con.execute("DELETE FROM meta WHERE key='graph_rules'")
        for table in ("possible_same_as", "merge_log"):
            con.execute(f"DROP TABLE {table}")
        con.execute("CREATE TABLE possible_same_as(a_id TEXT, b_id TEXT, score REAL, reason TEXT, PRIMARY KEY(a_id, b_id))")
        con.execute("CREATE TABLE merge_log(entity_id TEXT, surface TEXT, method TEXT, score REAL, reason TEXT)")
        old, new = (con.execute("SELECT id FROM entities WHERE name=?", (n,)).fetchone()[0] for n in ("NLP", "Acme"))
        con.execute("UPDATE mentions SET entity_id=? WHERE entity_id=?", (new, old))
        con.execute("DELETE FROM entities WHERE id=?", (old,))
    assert world.tables() != expected
    reopened = SqliteGraphStore(world.db, world.embedder, world.cache)
    assert world.tables() == expected and world.db.index_version() == version + 1 and reopened.validate() == []
    SqliteGraphStore(world.db, world.embedder, world.cache)
    assert world.db.index_version() == version + 1  # once


def test_group_names_cannot_collide(world):
    world.put("d1", ["Acme"], group="a|b")
    world.put("d2", ["Globex"], group="a")
    assert [e.name for e in world.store.entities(frozenset({"a|b"})).values()] == ["Acme"]
    assert [e.name for e in world.store.entities(AB).values()] == ["Globex"]


# ---------- reads ----------
def test_memoised_until_the_index_version_changes(world):
    world.put("d", [rel("Acme", "USES", "Atlas")])
    projection = world.store.projection(A)
    assert world.store.projection(A) is projection
    world.put("e", ["Globex"])
    assert world.store.projection(A) is not projection


def test_reads_do_not_query_per_row(world, monkeypatch):
    for i in range(6):
        world.put(f"d{i}", [rel("Acme", "USES", "Atlas"), rel("Acme", "HAS_CEO", ["Bob Stone", "Ada Lovelace"][i % 2])])
    queries = []
    connect = world.db.connect

    def traced():
        manager = connect()

        class Traced:
            def __enter__(self):
                con = manager.__enter__()
                con.set_trace_callback(queries.append)
                return con

            def __exit__(self, *exc):
                return manager.__exit__(*exc)

        return Traced()

    monkeypatch.setattr(world.db, "connect", traced)
    assert len(world.store.assertions(A)) == 3 and world.store.conflicts(A)
    assert len([q for q in queries if q.startswith("SELECT")]) < 20


def test_search_mentions_and_neighborhood(world):
    world.put("d", [rel("Acme", "USES", "Atlas"), rel("Acme", "HEADQUARTERED_IN", "Berlin"), rel("Berlin", "LOCATED_IN", "Germany"),
                    rel("Acme", "USES", "NLP", polarity="negative"), rel("Acme", "FOUNDED_ON", literal="1999")])  # fmt: skip
    store, acme = world.store, world.one("Acme")
    assert [e.name for e in store.search_entities("acm", A)] == ["Acme"]
    assert store.search_entities("acm", A, type="PERSON") == [] and len(store.search_entities("", A, limit=2)) == 2
    mention = store.mentions(acme.id, A, limit=1)[0]
    assert set(mention) == {"document_id", "document_title", "chunk_id", "page", "surface", "context"}
    assert mention["context"].startswith("Acme uses Atlas")
    near = store.neighborhood(acme.id, A)
    assert {n["name"] for n in near["nodes"]} == {"Acme", "Atlas", "Berlin"} and len(near["edges"]) == 2 and not near["truncated"]
    assert set(near["nodes"][0]) == {"id", "name", "type", "degree", "community_id", "mention_count"}
    assert set(near["edges"][0]) == {"id", "source", "target", "relation", "confidence", "support", "status"}
    assert len(store.neighborhood(acme.id, A, depth=2)["nodes"]) == 4
    small = store.neighborhood(acme.id, A, depth=2, limit=2)
    assert small["truncated"] and len(small["nodes"]) == 2
    (founded,) = store.assertions(A, relations={"FOUNDED_ON"})
    assert founded.literal and founded.object == "1999" and founded.object_id is None


def test_embedding_similarity_only_suggests(world):
    world.put("d", ["Atlas One", "Atlantis"], types={"Atlas One": "PRODUCT", "Atlantis": "PRODUCT"})
    (same,) = world.store.possible_same_as(world.one("Atlantis").id, A)
    assert same["entity"].name == "Atlas One" and same["score"] == 1.0 and len(world.store.entities(A)) == 2
    with world.db.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM entity_vectors").fetchone()[0] == 2
        assert con.execute("SELECT COUNT(*) FROM possible_same_as").fetchone()[0] == 0
    world.embedder.texts.clear()
    SqliteGraphStore(world.db, world.embedder, world.cache).entity_vectors(A)
    assert world.embedder.texts == []  # read back from the table


# ---------- projection ----------
@pytest.mark.parametrize("damping", [0.5, 0.85])
@pytest.mark.parametrize("include_relations", [True, False])
def test_ppr_matches_networkx(damping, include_relations):
    rnd = random.Random(3)
    entities, chunks = [f"e{i}" for i in range(30)], [f"c{i}" for i in range(20)]
    relations = [(f"a{i}", *rnd.sample(entities[:25], 2), rnd.randint(1, 5)) for i in range(40)]
    mentions = {(rnd.choice(entities[:28]), rnd.choice(chunks[:15])) for _ in range(40)}
    graph = nx.Graph()
    graph.add_nodes_from(entities + chunks)
    edges = [(s, o, np.log1p(n)) for _, s, o, n in relations] if include_relations else []
    for a, b, w in [*edges, *((e, c, 1.0) for e, c in mentions)]:
        graph.add_edge(a, b, weight=graph.get_edge_data(a, b, {"weight": 0})["weight"] + w)
    seeds = {"e1": 2.0, "e29": 1.0}, {"c3": 0.5, "c19": 0.25}  # e29 and c19 have no edges
    expected = nx.pagerank(graph, alpha=damping, personalization={**seeds[0], **seeds[1]}, tol=1e-13, max_iter=1000)
    got_e, got_c = Projection(entities, chunks, relations, mentions).ppr(*seeds, damping, include_relations)
    got = {**got_e, **got_c}
    assert sum(got.values()) == pytest.approx(1)
    assert max(abs(got.get(n, 0) - p) for n, p in expected.items()) < 1e-7


def test_ppr_edge_cases():
    graph = Projection(["e"], ["c"], [], [])
    assert graph.ppr({"unknown": 1}, {}, 0.5) == ({}, {})
    assert graph.ppr({"e": 1}, {}, 0.5) == ({"e": 1.0}, {})
    assert Projection([], [], [], []).ppr({}, {}, 0.5) == ({}, {})
    with pytest.raises(ValueError):
        graph.ppr({"e": 1}, {}, 1.0)


# ---------- communities ----------
def clique_edges(groups, size):
    return {(f"g{g:02}n{i:02}", f"g{g:02}n{j:02}"): 1.0 for g in range(groups) for i in range(size) for j in range(i + 1, size)}


@pytest.mark.parametrize("algorithm", ["leiden", "louvain"])
def test_detection(algorithm):
    edges = clique_edges(8, 6) | {(f"g{g:02}n00", f"g{g + 1:02}n00"): 1.0 for g in range(7)}
    found = com.detect(edges, "s", algorithm)
    assert sorted(len(c.members) for c in found if c.level == 0) == [6] * 8
    assert found == com.detect(dict(reversed(edges.items())), "s", algorithm)
    assert {c.id for c in found}.isdisjoint(c.id for c in com.detect(edges, "t", algorithm))
    assert com.detect({}, "s", algorithm) == []
    code = (
        "from test_graph import *; e=clique_edges(3,30)|{('g00n00','g01n00'):1.0};"
        f"print(*[c.id for c in com.detect(e,'s','{algorithm}',20)])"
    )
    env = {"PYTHONPATH": "backend:backend/tests", "PATH": ""}
    root = Path(__file__).parents[2]
    runs = {
        subprocess.run(
            [sys.executable, "-c", code], cwd=root, env=env | {"PYTHONHASHSEED": h}, capture_output=True, text=True, check=True
        ).stdout
        for h in "12"
    }
    assert len(runs) == 1 and runs != {"\n"}


@pytest.mark.parametrize("algorithm", ["leiden", "louvain"])
def test_hierarchy_splits_large_clusters(algorithm):
    rnd = random.Random(1)
    edges = {tuple(sorted(rnd.sample([f"{g}n{i}" for i in range(40)], 2))): 1.0 for g in "xyz" for _ in range(150)}
    found = com.detect(edges, "s", algorithm)
    by_id = {c.id: c for c in found}
    assert len(by_id) == len(found) and {c.level for c in found} >= {0, 1}
    assert all(set(c.members) < set(by_id[c.parent_id].members) for c in found if c.parent_id)


def test_communities_reuse_summaries_of_unaffected_parts(world):
    world.put("d1", [rel("Acme", "USES", "Atlas"), rel("Acme", "HEADQUARTERED_IN", "Berlin"), "Initech"])
    world.put("d2", [rel("Bob Stone", "WORKS_FOR", "Globex")])
    first = world.store.communities(A)
    assert world.store.community_report == {"communities": 2, "regenerated": 2, "reused": 0, "failed": 0}
    acme = next(c for c in first if "Acme" in c.title)
    assert "Acme - uses - Atlas" in acme.summary and acme.size == 3 and acme.summary_kind == "extractive"
    evidence = {e.id for a in world.store.assertions(A) for e in a.evidence}
    assert acme.evidence_ids and set(acme.evidence_ids) <= evidence
    assert world.one("Initech", A).community_id is None and world.one("Acme", A).community_id == acme.id
    assert {frozenset(d) for d in world.cache.deps.values()} == {frozenset({"doc:d1"}), frozenset({"doc:d2"})}
    with world.db.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM communities").fetchone()[0] == 2
    reopened = SqliteGraphStore(world.db, world.embedder, StubCache())
    assert reopened.communities(A) == first and reopened.community_report == {}  # read back, not rebuilt

    world.put("d3", [rel("Ada Lovelace", "WORKS_FOR", "Globex")])
    with world.db.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM communities").fetchone()[0] == 0  # no text of an older graph stays
    second = world.store.communities(A)
    assert world.store.community_report == {"communities": 2, "regenerated": 1, "reused": 1, "failed": 0}
    assert acme in second and world.store.communities(A, level=5) == []


class StubLLM:
    provider = "stub"

    def __init__(self, data):
        self.data, self.calls = data, []

    def model_for(self, tier):
        return f"model-{tier}"

    def complete_json(self, **kw):
        self.calls.append(kw)
        return LLMResult(data=self.data, usage=Usage(provider="stub", model="m"))


def test_llm_summaries_and_fallback(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "y").mkdir()
    good = StubLLM({"title": "T", "summary": "S", "statements": [1, 99]})
    world = World(tmp_path / "x", llm=good)
    world.put("d", [rel("Acme", "USES", "Atlas")])
    (c,) = world.store.communities(A)
    assert (c.title, c.summary_kind, len(c.evidence_ids)) == ("T", "llm", 1) and good.calls[0]["tier"] == "small"
    assert json.loads(next(iter(world.cache.data.values())))["_llm"] is True
    bad = World(tmp_path / "y", llm=StubLLM({"title": "T", "summary": "S", "statements": [99]}))
    bad.put("d", [rel("Acme", "USES", "Atlas")])
    (c,) = bad.store.communities(A)
    assert c.summary_kind == "extractive" and bad.store.community_report["failed"] == 1


# ---------- names that come from the document title ----------
def we(world, doc, target, *, source="Acme", source_type="ORGANIZATION", mentions=("Acme",), group="a"):
    """A document whose first chunk holds `mentions` and whose second says 'we use <target>'."""
    world.put(doc, list(mentions), group)
    text = f"We use {target}."
    entity = {"name": target, "type": TYPES[target], "start": 7, "end": 7 + len(target), "confidence": 0.8}
    r = rel(source, "USES", target, predicate="use", source_type=source_type, target_type=TYPES[target], quote=text, start=0,
            end=len(text), title_endpoint="source")  # fmt: skip
    with world.db.write() as con:
        con.execute("INSERT INTO chunks(id,document_id,ordinal,text,sha256) VALUES(?,?,1,?,'s')", (f"{doc}#1", doc, text))
        con.execute("INSERT INTO raw_extractions VALUES(?,?,?)", (
            f"{doc}#1", json.dumps({"entities": [entity], "aliases": [], "extractor": "x"}), json.dumps({"relations": [r], "extractor": "x"})))  # fmt: skip
        return world._finish(con, {doc})


def test_a_title_name_needs_a_mention_in_the_same_document(world):
    assert we(world, "d1", "Atlas")["dropped"]["relations"] == 0
    (a,) = world.store.assertions(A)
    (e,) = a.evidence
    assert (a.subject, a.relation, a.object, e.origin, e.quote) == ("Acme", "USES", "Atlas", "title", "We use Atlas.")
    assert world.store.validate() == [] and world.store.entity(a.subject_id, A).mention_count == 1  # no mention was invented
    world.put("d1", ["Globex"])
    for doc, kw in {"d2": {"mentions": ("Globex",)}, "d3": {"source_type": "PRODUCT"}}.items():  # elsewhere, or another type
        world.put("d4", ["Acme"])
        assert we(world, doc, "Atlas", **kw)["dropped"]["relations"] == 1
        world.delete(doc)
    assert world.store.assertions(A) == [] and world.store.validate() == []


def test_a_title_name_resolves_within_its_group_and_shows_nothing_to_others(world):
    we(world, "d1", "Atlas", source="Lovelace", source_type="PERSON", mentions=("Ada Lovelace", "Lovelace"))
    before = world.view(A)
    we(world, "d2", "NLP", group="b", mentions=("Acme",))
    assert world.view(A) == before and [x.subject for x in world.store.assertions(A)] == ["Ada Lovelace"]
    assert [x.subject for x in world.store.assertions(B)] == ["Acme"] and world.store.validate() == []


def test_evidence_of_an_older_database_gets_an_origin(world):
    world.put("d1", [rel("Acme", "USES", "Atlas")])
    with world.db.write() as con:
        con.execute("ALTER TABLE evidence DROP COLUMN origin")
        con.execute("UPDATE meta SET value='2' WHERE key='graph_rules'")
    store = SqliteGraphStore(world.db, world.embedder, world.cache)
    assert [e.origin for a in store.assertions(A) for e in a.evidence] == ["text"] and store.validate() == []
