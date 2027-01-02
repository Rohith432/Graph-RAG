"""Offline answer to "compare X and Y": what the documents say about each, side by side, without a verdict."""

from __future__ import annotations

from .chain import Walker
from .draft import Draft
from .statements import expresses
from .text import Question, squash, terms

MAX_SIDES = 4
MAX_FACTS = 4


def compare(draft: Draft, walker: Walker, question: Question) -> str | None:
    """None when fewer than two things are named or nothing was found about any of them."""
    sides = {}
    for link in sorted(question.links, key=lambda x: question.text.find(x.matched_text)):
        sides.setdefault(link.matched_text.casefold(), link.entity)
    sides = dict(list({e.id: e for e in sides.values()}.items())[:MAX_SIDES])
    if len(sides) < 2:
        return None
    facts = {i: [a for a in walker.about(i) if a.polarity == "positive" and walker.holds_then(a)] for i in sides}
    if question.intents:
        facts = {i: [a for a in known if a.relation in question.intents] for i, known in facts.items()}
    shared = set.intersection(*({a.relation for a in known} for known in facts.values()))
    blocks, found = [], 0
    for i, entity in sides.items():
        # What is known about every side comes first: that is what can be compared.
        facts[i].sort(key=lambda a: (a.relation not in shared, a.relation == "OTHER", a.relation, -a.support, a.id))
        lines = []
        for a in facts[i][:MAX_FACTS]:
            if draft.add_assertion(a, object_first=a.subject_id != i):
                lines.append(f"- {draft.render(draft.claims[-1])}")
        if not lines:
            forms = [squash(n) for n in (entity.name, *entity.aliases)]
            for chunk, s in _sentences(draft, forms, question):
                if draft.add(f"“{' '.join(s.split())}”", "explicit", [(chunk, s)]):
                    lines.append(f"- {draft.render(draft.claims[-1])}")
        found += bool(lines)
        blocks.append("\n".join([f"{entity.name}:", *(lines or ["- The documents found do not say."])]))
    return "\n\n".join(blocks) if found else None


def _sentences(draft: Draft, forms: list[str], question: Question) -> list[tuple[str, str]]:
    """The two sentences that name this side and share most with the question."""

    def shared(s: str) -> int:
        return len(terms(s) & question.attributes) + sum(expresses(s, r) for r in question.intents)

    about = [(c, s) for c, s in draft.sources.trusted_sentences() if any(f in squash(s) and f != squash(s) for f in forms)]
    about = [(c, s) for c, s in about if shared(s) or not (question.attributes or question.intents)]
    return sorted(about, key=lambda x: -shared(x[1]))[:2]
