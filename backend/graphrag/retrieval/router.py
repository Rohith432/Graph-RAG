"""Transparent rules that choose a mode for 'auto'. Returns the rule name, which the trace shows."""

from __future__ import annotations

import re

from ..models import LinkedEntity

_GLOBAL = re.compile(
    r"\b(overview|overall|summar(y|ies|i[sz]e[sd]?)|themes?|topics?|trends?|patterns?|in general|big picture|high[- ]level"
    r"|main (points?|ideas?|findings?|issues?|risks?|subjects?)|key (points?|ideas?|findings?|takeaways?|issues?|risks?)"
    r"|across (all|the|these|every)|all (of )?(the |these )?(documents?|files?|reports?|sources?|companies|organi[sz]ations|people|projects)"
    r"|(documents?|corpus|collection) (about|cover|discuss)|how many|most (common|frequent|important|mentioned))\b",
    re.IGNORECASE,
)
# "the company that acquired X", "the founder of the firm which ...", "X's parent company's CEO"
_CHAIN = re.compile(
    r"\b(the|a|an|any|which|what)\s+(\w+\s+){1,3}(that|which|who|whose|where)\s+\w+"
    r"|\bof\s+the\s+(\w+\s+){1,3}(of|that|which|who|whose|behind)\b"
    r"|['’]s\s+(\w+\s+){0,2}\w+['’]s\s"
    r"|\b(connect(ed|ion|s)?|relat(ed|ion|ionship)|link(ed|s)?)\s+(between|to|with)\b",
    re.IGNORECASE,
)


def route(question: str, links: list[LinkedEntity]) -> tuple[str, str]:
    # Candidates of one ambiguous name are one mention, and an embedding guess is not a name the question contains.
    named = {x.matched_text.casefold() for x in links if x.method != "embedding"}
    if not named and _GLOBAL.search(question):
        return "global", "aggregate_wording_without_named_entity"
    if len(named) >= 2:
        return "multi_hop", "two_or_more_named_entities"
    if _CHAIN.search(question):
        return "multi_hop", "relational_chaining_wording"
    return "local", "default"
