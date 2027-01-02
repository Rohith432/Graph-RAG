"""Entity resolution: a pure function of the multiset of raw mentions and stated aliases.

It is run for one access group at a time, so "corpus" below means the documents of that group.

Precision first. A false merge corrupts many answers, a false split is visible and fixable, so anything uncertain stays
separate and is reported as a `Link` (stored as possible_same_as).

The unit of resolution is a node (type group, normalised name). Short forms (bare surnames, acronyms, names stated as an
alias of several things) are resolved per document, so one node can contribute mentions to several entities.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

from rapidfuzz.distance import Levenshtein

from ..ontology import ENTITY_TYPES

Strategy = Literal["exact", "rules"]
Key = tuple[str, str]  # (type group, normalised name)

MERGE_JACCARD = 0.90
LINK_JACCARD = 0.70
MAX_LINKS = 10  # per ambiguous short form

# Extractors often disagree among these for the same thing; every other type only matches itself.
_CONFUSABLE = frozenset({"ORGANIZATION", "PRODUCT", "TECHNOLOGY", "PROJECT", "CONCEPT"})
_LEGAL = frozenset(
    "inc incorporated corp corporation ltd limited llc llp plc gmbh ag sa sas srl bv nv oy ab kk pty pvt co company".split()
)
_TITLES = frozenset("mr mrs ms mx miss dr prof professor sir dame rev hon".split())
# "Google Research" is a part of Google, not its full name.
_SUBUNITS = frozenset(
    "research lab labs foundation ventures cloud division department team unit office institute university press "
    "europe asia africa america americas uk us usa india china japan germany france international".split()
)
_CREDENTIALS = frozenset({"phd", "md"})
_GENERATIONS = frozenset("jr sr ii iii iv".split())
_MINOR = frozenset("of and the for in on at to a an de".split())
_ACRONYM = re.compile(r"[A-Z][A-Z0-9]{1,5}")
_NUMBER = re.compile(r"\d+(?:\.\d+)*")


@lru_cache(maxsize=65536, typed=True)  # 1 and 1.0 are equal but are written differently
def stable_id(prefix: str, *parts: object) -> str:
    """Length-prefixed so that no two different part lists can produce the same input."""
    raw = "".join(f"{len(s)}:{s}" for s in ("" if p is None else str(p) for p in parts))
    return f"{prefix}_{hashlib.sha256(raw.encode('utf-8', 'surrogatepass')).hexdigest()[:20]}"


def type_group(type_: str) -> str:
    return "THING" if type_ in _CONFUSABLE else type_


@lru_cache(maxsize=65536)
def _tokens(name: str, group: str) -> tuple[str, ...]:
    s = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name).casefold())
    s = re.sub(r"['’`]", "", s).replace("&", " and ")
    if group != "PERSON":  # "U.S.A." -> "usa"; initials of people stay separate tokens
        s = re.sub(r"\b(?:\w\.){2,}", lambda m: m[0].replace(".", "") + " ", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    s = re.sub(r"[^\w.+#]|_", " ", s)
    words = s.split()
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    return tuple(words)


@lru_cache(maxsize=65536)
def normalise(name: str, type_: str) -> str:
    """Matching key of a name. `type_` may be an entity type or a type group."""
    group = type_group(type_)
    words = list(_tokens(name, group))
    if group == "THING":
        while len(words) > 1 and words[-1] in _LEGAL:
            words.pop()
    elif group == "PERSON":
        while len(words) > 1 and words[0] in _TITLES:
            words.pop(0)
        while len(words) > 1 and words[-1] in _CREDENTIALS:
            words.pop()
    return " ".join(words) or " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def _is_acronym(surface: str) -> bool:
    return bool(_ACRONYM.fullmatch(surface.strip().replace(".", "")))


def _person_parts(norm: str) -> tuple[list[str], str, str]:
    """(given names, surname, generation suffix)."""
    words = norm.split()
    generation = words.pop() if len(words) > 1 and words[-1] in _GENERATIONS else ""
    return words[:-1], words[-1], generation


def _is_short_person(norm: str) -> bool:
    given, _, _ = _person_parts(norm)
    return all(len(g) == 1 for g in given)  # bare surname or "J. Smith"


def canonical_surface(surfaces: Mapping[str, int], type_: str) -> str:
    """Full forms before short forms, then most frequent, then longest, then alphabetical."""
    if len(surfaces) == 1:  # most entities
        return next(iter(surfaces))
    person = type_ == "PERSON"

    def rank(s: str) -> tuple:
        short = _is_short_person(normalise(s, type_)) if person else _is_acronym(s)
        return (short, -surfaces[s], -len(s), s)

    return min(surfaces, key=rank)


def majority_type(types: Mapping[str, int]) -> str:
    return next(iter(types)) if len(types) == 1 else min(types, key=lambda t: (-types[t], ENTITY_TYPES.index(t)))


@dataclass(frozen=True)
class ResolvedEntity:
    id: str
    type: str
    name: str
    norm_name: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class Merge:
    entity_id: str
    surface: str
    method: str
    score: float
    reason: str


@dataclass(frozen=True)
class Link:
    a_id: str
    b_id: str
    score: float
    reason: str


@dataclass
class Resolution:
    entities: dict[str, ResolvedEntity]
    links: list[Link]
    merges: list[Merge]
    _whole: dict[Key, str]
    _by_document: dict[tuple[str, Key], str]

    def entity_id(self, document_id: str, name: str, type_: str) -> str | None:
        key = (type_group(type_), normalise(name, type_))
        return self._by_document.get((document_id, key)) or self._whole.get(key)


@dataclass(slots=True)
class _Node:
    """Counts per document are plain dicts: every ingestion builds all nodes again, and creating Counters dominated that."""

    docs: dict[str, tuple[dict[str, int], dict[str, int]]] = field(default_factory=dict)  # document -> (surfaces, types)
    surfaces: Counter = field(default_factory=Counter)  # over all documents
    types: dict[str, int] = field(default_factory=dict)

    def add(self, doc: str, name: str, type_: str, count: int) -> None:
        own = self.docs.get(doc)
        if own is None:
            own = self.docs[doc] = ({}, {})
        for counts, value in ((own[0], name), (own[1], type_), (self.surfaces, name), (self.types, type_)):
            counts[value] = counts.get(value, 0) + count


# ---------- pairwise rules ----------
def _numbers_differ(a: str, b: str) -> bool:
    return _NUMBER.findall(a) != _NUMBER.findall(b)


@lru_cache(maxsize=65536)
def _grams(s: str) -> frozenset[str]:
    return frozenset(s[i : i + 3] for i in range(max(1, len(s) - 2)))


def _informative(s: str) -> bool:
    if len(s) < 6 and " " not in s:
        return False
    counts = Counter(s)
    return -sum(c / len(s) * math.log2(c / len(s)) for c in counts.values()) >= 1.5


def _spelling_only(a: str, b: str) -> bool:
    """Same words, each at most one edit apart in a long word with the same first letter (not north/south, iran/iraq)."""
    x, y = a.split(), b.split()
    return len(x) == len(y) and all(
        p == q
        or (min(len(p), len(q)) >= 4 and (p + "s" == q or q + "s" == p))
        or (min(len(p), len(q)) >= 6 and p[0] == q[0] and Levenshtein.distance(p, q) <= 1)
        for p, q in zip(x, y, strict=True)
    )


def _given_compatible(a: list[str], b: list[str]) -> bool:
    return all(p == q or (1 in (len(p), len(q)) and p[0] == q[0]) for p, q in zip(a, b, strict=False))


def _spelling(group: str, a: str, b: str, jaccard: float) -> tuple[str, float] | None:
    """("merge" | "link", score) or None when vetoed or too different."""
    if _numbers_differ(a, b):
        return None
    if len(a.replace(" ", "")) >= 4 and a.replace(" ", "") == b.replace(" ", ""):
        return "merge", 1.0
    if jaccard < LINK_JACCARD or not (_informative(a) and _informative(b)):
        return None
    if group == "PERSON":  # different spellings of a person's name may be different people
        (ga, _, xa), (gb, _, xb) = _person_parts(a), _person_parts(b)
        same_initials = [g[0] for g in ga] == [g[0] for g in gb]
        return ("link", jaccard) if same_initials and xa == xb else None
    if jaccard >= MERGE_JACCARD and _spelling_only(a, b):
        return "merge", jaccard
    return "link", jaccard


def _similar_pairs(names: list[str]) -> Iterable[tuple[str, str, float]]:
    """All pairs with trigram Jaccard >= LINK_JACCARD or equal once spaces are removed (prefix filter, no n^2 scan)."""
    grams = {n: _grams(n) for n in names}
    rarity = Counter(g for gs in grams.values() for g in gs)
    index: dict[str, list[str]] = defaultdict(list)
    compact: dict[str, list[str]] = defaultdict(list)
    for n in names:
        gs = grams[n]
        prefix = sorted(gs, key=lambda g: (rarity[g], g))[: len(gs) - math.ceil(LINK_JACCARD * len(gs)) + 1]
        found = {m for g in prefix for m in index[g] if LINK_JACCARD <= len(grams[m]) / len(gs) <= 1 / LINK_JACCARD}
        found.update(compact[n.replace(" ", "")])
        for m in found:
            shared = len(gs & grams[m])
            yield m, n, shared / (len(gs) + len(grams[m]) - shared)
        for g in prefix:
            index[g].append(n)
        compact[n.replace(" ", "")].append(n)


# ---------- clustering ----------
class _Clusters:
    """Agglomerative merging where a merge must survive a veto against every member pair."""

    def __init__(self, keys: Iterable[Key], rank: Callable[[Key], tuple]):
        self.rank = rank
        self.root = {k: k for k in keys}  # member -> representative
        self.members = {k: [k] for k in self.root}
        self.why: dict[Key, tuple[str, float]] = {}  # member -> how it joined

    def merge(self, a: Key, b: Key, method: str, score: float, through_representatives: bool) -> bool:
        ra, rb = self.root[a], self.root[b]
        if ra == rb:
            return True
        if through_representatives and (ra, rb) != (a, b):
            return False  # no transitive chaining through a mere member
        for x in self.members[ra]:
            for y in self.members[rb]:
                nx, ny = _NUMBER.findall(x[1]), _NUMBER.findall(y[1])
                if nx and ny and nx != ny:
                    return False
        keep, drop = sorted((ra, rb), key=self.rank)
        for m in self.members.pop(drop):
            self.root[m] = keep
            self.members[keep].append(m)
            self.why.setdefault(m, (method, score))
        self.why.setdefault(a if b == keep else b, (method, score))
        return True


def _stated_aliases(nodes: Mapping[Key, _Node], aliases: Iterable[tuple[str, str, str]]) -> dict[Key, dict[Key, set[str]]]:
    """alias node -> name node -> documents stating it. Both must be mentioned somewhere with compatible types."""
    targets: dict[Key, dict[Key, set[str]]] = defaultdict(lambda: defaultdict(set))
    groups = sorted({g for g, _ in nodes})
    for doc, name, alias in set(aliases):
        if _is_acronym(name) and not _is_acronym(alias):
            name, alias = alias, name
        for g in groups:
            n, a = (g, normalise(name, g)), (g, normalise(alias, g))
            if n != a and n in nodes and a in nodes:
                na, nn = _NUMBER.findall(a[1]), _NUMBER.findall(n[1])
                if not (na and nn and na != nn):
                    targets[a][n].add(doc)
    for a in sorted(targets):  # "A (B)" in one place and "B (A)" in another: keep short -> long
        for n in sorted(targets[a]):
            if a in targets.get(n, ()) and (len(a[1]), a[1]) > (len(n[1]), n[1]):
                targets[n][a] |= targets[a].pop(n)
    return {a: dict(t) for a, t in targets.items() if t}


def _initials(surfaces: Iterable[str], group: str) -> set[str]:
    out = set()
    for s in surfaces:
        words = _tokens(s, group)
        major = [w for w in words if w not in _MINOR]
        for ws in (words, major, normalise(s, group).split(), [w for w in major if w not in _LEGAL]):
            if len(ws) > 1:
                out.add("".join(w[0] for w in ws))
    return out


def resolve(
    mentions: Iterable[tuple[str, str, str]],
    aliases: Iterable[tuple[str, str, str]] = (),
    strategy: Strategy = "rules",
    first_seen: Mapping[tuple[str, str, str], tuple[int, int]] | None = None,
) -> Resolution:
    """mentions: (document id, surface, type); aliases: (document id, name, alias); first_seen: earliest position of a
    mention in its document. Without positions the head-word rule, which depends on them, does nothing."""
    if strategy not in ("exact", "rules"):
        raise ValueError(f"unknown resolution strategy: {strategy}")
    nodes: dict[Key, _Node] = {}
    for (doc, name, type_), count in sorted(Counter(mentions).items()):
        key = (type_group(type_), normalise(name, type_))
        if key not in nodes:
            nodes[key] = _Node()
        nodes[key].add(doc, name, type_, count)
    surfaces = {k: n.surfaces for k, n in nodes.items()}
    types = {k: majority_type(n.types) for k, n in nodes.items()}

    def rank(k: Key) -> tuple:
        short = _is_short_person(k[1]) if k[0] == "PERSON" else any(map(_is_acronym, surfaces[k]))
        return (short, -surfaces[k].total(), -len(k[1]), k)

    clusters = _Clusters(sorted(nodes), rank)
    attached: dict[tuple[str, Key], tuple[Key, str]] = {}  # (document, short node) -> (cluster root, method)
    links: list[tuple[Key, Key, float, str]] = []
    if strategy == "rules":
        position: dict[tuple[str, Key], tuple[int, int]] = {}
        for (doc, name, type_), at in (first_seen or {}).items():
            where = (doc, (type_group(type_), normalise(name, type_)))
            position[where] = min(position.get(where, at), at)
        _apply_rules(nodes, surfaces, types, clusters, attached, links, _stated_aliases(nodes, aliases))
        _attach_head_words(nodes, types, clusters, attached, links, position)
        _settle(nodes, clusters, attached)
    return _assemble(nodes, surfaces, clusters, attached, links)


def _apply_rules(nodes, surfaces, types, clusters: _Clusters, attached, links, stated) -> None:
    short_person = {k for k in nodes if k[0] == "PERSON" and _is_short_person(k[1])}
    acronym = {k for k in nodes if k[0] != "PERSON" and any(map(_is_acronym, surfaces[k]))}

    by_initials: dict[Key, set[Key]] = defaultdict(set)
    by_surname: dict[str, set[Key]] = defaultdict(set)
    for k in nodes:
        if k[0] == "PERSON":
            if k not in short_person:
                by_surname[_person_parts(k[1])[1]].add(k)
        elif k not in acronym:
            for i in _initials(surfaces[k], k[0]):
                by_initials[(k[0], i)].add(k)

    def candidates(k: Key) -> set[Key]:
        """Full names this short form could stand for, anywhere in the corpus."""
        if k in short_person:
            given, surname, generation = _person_parts(k[1])
            return {
                c
                for c in by_surname[surname]
                if _given_compatible(given, _person_parts(c[1])[0]) and generation in ("", _person_parts(c[1])[2])
            }
        return by_initials[k] if k in acronym else set()

    # Names whose meaning depends on the document.
    split = {a for a, t in stated.items() if len(t) > 1 or a in short_person}
    for a in acronym & stated.keys():
        ((target, docs),) = list(stated[a].items())[:1]
        if any(doc not in docs and doc in nodes[c].docs for c in candidates(a) - {target} for doc in nodes[a].docs):
            split.add(a)

    for a in sorted(stated.keys() - split):
        (target,) = stated[a]
        if target not in split:
            clusters.merge(a, target, "alias", 1.0, through_representatives=False)

    by_group: dict[str, list[str]] = defaultdict(list)
    for g, n in sorted(nodes.keys() - split - short_person):
        by_group[g].append(n)
    pairs = []
    for g, names in by_group.items():
        for a, b, jaccard in _similar_pairs(names):
            if verdict := _spelling(g, a, b, jaccard):
                pairs.append((verdict[0] != "merge", -verdict[1], *sorted(((g, a), (g, b)))))
    for only_link, neg, a, b in sorted(pairs):
        if only_link or not clusters.merge(a, b, "spelling", -neg, through_representatives=True):
            links.append((a, b, -neg, "similar spelling"))

    for full in by_surname.values():  # "John Smith" / "John A. Smith"
        by_first: dict[str, list[Key]] = defaultdict(list)
        for k in sorted(full):
            by_first[_person_parts(k[1])[0][0]].append(k)
        for same in by_first.values():
            plain = [k for k in same if len(_person_parts(k[1])[0]) == 1]
            links += [(p, k, 0.6, "same first and last name") for p in plain for k in same if k not in plain][:MAX_LINKS]

    for k in sorted(short_person | acronym | split):
        if k not in split and (len(clusters.members[clusters.root[k]]) > 1):
            continue  # already merged everywhere through a stated alias
        targets = {t: d for t, d in stated.get(k, {}).items() if t not in split}
        corpus = {clusters.root[c] for c in candidates(k) - split}
        for doc in sorted(nodes[k].docs):
            said = {clusters.root[t] for t, docs in targets.items() if doc in docs}
            local = {clusters.root[c] for c in candidates(k) - split if doc in nodes[c].docs}
            everywhere = {clusters.root[t] for t in targets} if len(stated.get(k, ())) == 1 and k in acronym else set()
            if len(said) == 1:
                attached[doc, k] = (*said, "alias")
            elif not said and len(everywhere) == 1 and local <= everywhere:
                attached[doc, k] = (*everywhere, "alias")
            elif not said and local and local == corpus and len(local) == 1 and not targets:
                (c,) = local
                if types[c] == types[k]:
                    attached[doc, k] = (c, "surname" if k in short_person else "acronym")
        options = sorted(corpus | {clusters.root[t] for t in targets})[:MAX_LINKS]
        links += [(k, c, 0.5, "short form with no single certain match") for c in options]


def _attach_head_words(nodes, types, clusters: _Clusters, attached, links, position) -> None:
    """ "Acme Turbines ... Acme": a bare first part of an organisation's name, used after the full name.

    It must fit one organisation in the whole corpus: "Acme Analytics", or a product "Acme One", anywhere rules it out.
    """
    by_head: dict[Key, set[Key]] = defaultdict(set)
    for group, name in nodes:
        words = name.split()
        for i in range(1, len(words)) if group == "THING" else ():
            by_head[group, " ".join(words[:i])].add((group, name))
    for k in sorted(by_head.keys() & nodes.keys()):
        if types[k] != "ORGANIZATION" or len(k[1]) < 4 or len(clusters.members[clusters.root[k]]) > 1:
            continue
        homes = {clusters.root[c] for c in by_head[k]}
        full = by_head[k]
        if len(homes) > 1 or any(types[c] != "ORGANIZATION" or _numbers_differ(k[1], c[1]) for c in full):
            continue
        if any(_SUBUNITS & set(c[1].split()[len(k[1].split()) :]) for c in full):
            continue
        (home,) = homes
        both = [doc for doc in sorted(nodes[k].docs) if any((doc, c) in position for c in full) and (doc, k) in position]
        if any(position[doc, k] < min(position[doc, c] for c in full if (doc, c) in position) for doc in both):
            continue  # the short name is introduced on its own, so it may be a parent organisation
        for doc in both:
            attached.setdefault((doc, k), (home, "head word"))
        if both:
            links.append((k, home, 0.5, "short form with no single certain match"))


def _settle(nodes, clusters: _Clusters, attached) -> None:
    """A short form can be attached to another short form that is itself attached: follow that within the document.

    Attachments that run in a circle, or end at a name with no document of its own left, are dropped.
    """
    final = {}
    for (doc, k), (home, method) in attached.items():
        seen = {k}
        while (doc, home) in attached and home not in seen:
            seen.add(home)
            home = attached[doc, home][0]
        if home not in seen:
            final[doc, k] = (home, method)
    kept = {clusters.root[k] for k, node in nodes.items() if any((doc, k) not in final for doc in node.docs)}
    attached.clear()
    attached.update({at: to for at, to in final.items() if to[0] in kept})


def _assemble(nodes, surfaces, clusters: _Clusters, attached, links) -> Resolution:
    whole_surfaces: dict[Key, Counter] = defaultdict(Counter)  # of nodes that belong entirely to the cluster
    all_surfaces: dict[Key, Counter] = defaultdict(Counter)
    type_counts: dict[Key, Counter] = defaultdict(Counter)
    for k in sorted(nodes):
        root = clusters.root[k]
        for doc, (names, kinds) in nodes[k].docs.items():
            home = attached.get((doc, k), (root, ""))[0]
            all_surfaces[home].update(names)
            type_counts[home].update(kinds)
            if home == root:
                whole_surfaces[root].update(names)

    ids: dict[Key, str] = {}
    entities: dict[str, ResolvedEntity] = {}
    for root, names in all_surfaces.items():
        type_ = majority_type(type_counts[root])
        name = canonical_surface(whole_surfaces[root], type_)
        norm = normalise(name, type_)
        ids[root] = eid = stable_id("ent", type_, norm)
        entities[eid] = ResolvedEntity(eid, type_, name, norm, tuple(sorted(set(names) - {name})))

    whole = {k: ids[clusters.root[k]] for k in nodes if clusters.root[k] in ids}
    by_document = {at: ids[home] for at, (home, _) in attached.items()}

    merges = {
        Merge(ids[clusters.root[k]], s, method, round(score, 4), "merged in every document")
        for k, (method, score) in clusters.why.items()
        if clusters.root[k] in ids and entities[ids[clusters.root[k]]].norm_name != k[1]
        for s in surfaces[k]
    } | {
        Merge(ids[home], s, method, 1.0, "merged within documents that name the full form")
        for (doc, k), (home, method) in attached.items()
        for s in nodes[k].docs[doc][0]
    }
    best: dict[tuple[str, str], tuple[float, str]] = {}
    for a, b, score, reason in links:
        if a in whole and b in whole and whole[a] != whole[b]:
            pair = (min(whole[a], whole[b]), max(whole[a], whole[b]))
            best[pair] = max(best.get(pair, (0.0, "")), (round(score, 4), reason))
    return Resolution(
        entities=entities,
        links=[Link(a, b, s, r) for (a, b), (s, r) in sorted(best.items())],
        merges=sorted(merges, key=lambda m: (m.entity_id, m.surface, m.method)),
        _whole=whole,
        _by_document=by_document,
    )
