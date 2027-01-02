"""Answers written by a model, rebuilt here from the claims whose quotes were found in the retrieved text."""

from __future__ import annotations

import re
import secrets
from typing import Any

from ..config import Settings
from ..interfaces import LLM, GraphStore
from ..models import Answer, Assertion, Community, Intent, Principal, RetrievalResult
from ..prompts import load
from .draft import Draft, clean_claim, weak_evidence
from .evidence import Block, Sources, pack, tokens
from .listing import list_answer
from .statements import statement
from .text import read_question

MAX_MAP_CALLS = 4
MAX_CLAIMS = 8


def neutral(text: str) -> str:
    """Untrusted text without anything that looks like a marker line or a block label."""
    return re.sub(r"\[\s*([CP]\d+)\s*\]", r"(\1)", re.sub(r"[<＜]{3,}|[>＞]{3,}", " ", text))


def fenced(body: str) -> str:
    code = secrets.token_hex(8)
    return f"<<<DATA {code}>>>\n{body}\n<<<END {code}>>>"


class LLMGenerator:
    def __init__(self, settings: Settings, llm: LLM, graph: GraphStore):
        self._settings, self._llm, self._graph = settings, llm, graph
        self._prompts = {name: load(name) for name in ("answer", "global_reduce")}
        # Part of the answer cache key and recorded with each answer: another prompt version is another generator.
        versions = ", ".join(p.id for p in self._prompts.values())
        self.name = f"{llm.provider}:{llm.model_for('medium')} ({versions})"

    def answer(self, result: RetrievalResult, principal: Principal, intent: Intent | None = None) -> Answer:
        sources = Sources(result)
        if intent and intent.route == "list":  # a model that sees ten passages cannot list or count what is in all of them
            listed = list_answer(
                self._graph, principal, Draft(result, sources, "offline-extractive"), asked=True, may_abstain=False
            )
            if listed:
                return listed
        draft = Draft(result, sources, self.name)
        reason = weak_evidence(result, self._settings)
        if reason:
            return draft.abstain(reason)
        if not (result.mode == "global" and result.communities and self._global(draft, principal)):
            blocks, assertions = pack(result, sources, self._settings.context_tokens)
            if not blocks:
                return draft.abstain("Nothing relevant was found.")
            labels = {f"C{i}": b for i, b in enumerate(blocks, 1)}
            body = evidence_text(labels, assertions)
            for text, kind, citations in self._ask(draft, body, labels, "answer"):
                draft.add(text, kind, citations)
        return draft.finish(self._graph, principal, read_question(result.question, result.entities))

    def _ask(self, draft: Draft, body: str, labels: dict[str, Block], task: str) -> list[tuple[str, Any, list[tuple[str, str]]]]:
        """Claims as the model gave them, block labels replaced by chunk ids ("" for a label that was never shown)."""
        user = f"{fenced(body)}\n\nQuestion: {draft.result.question}"
        prompt = self._prompts["answer"]
        data = self._llm.complete_json(task=task, system=prompt.system, user=user, schema=prompt.schema, tier="medium").data
        if not data["answerable"]:
            return []
        out = []
        for claim in data["claims"][:MAX_CLAIMS]:
            citations = []
            for c in claim["citations"]:
                block = labels.get(c["chunk"].strip(" []"))
                citations.append((block.source.chunk_id if block else "", c["quote"]))
            out.append((clean_claim(claim["text"]), claim["kind"], citations))
        return out

    def _global(self, draft: Draft, principal: Principal) -> bool:
        """Map over community summaries, then one reduce call. False when the communities have no evidence to cite."""
        communities = draft.result.communities
        members = {e for c in communities for e in c.entity_ids}
        by_evidence = {
            e.id: (a, e)
            for a in (self._graph.assertions(principal.groups, entity_ids=members) if members else [])
            for e in a.evidence
        }
        labels: dict[str, Block] = {}
        findings: list[tuple[str, str, list[tuple[str, str]]]] = []
        for batch in self._batches(draft.sources, communities, by_evidence, labels):
            for text, kind, citations in self._ask(draft, batch, labels, "global_map"):
                checked = draft.check(citations)
                if checked is None or not text:
                    draft.dropped += 1
                else:
                    findings.append((text, kind, checked))
        if not labels:
            return False
        if findings:
            self._reduce(draft, findings)
        return True

    def _batches(
        self, sources: Sources, communities: list[Community], by_evidence: dict[str, Any], labels: dict[str, Block]
    ) -> list[str]:
        batches: list[str] = []
        current, size = "", 0
        for c in communities:
            own: dict[str, Block] = {}
            facts = [by_evidence[i] for i in c.evidence_ids if i in by_evidence]
            text = f"## Theme: {neutral(c.title)}\nSummary (a hint, not citable): {neutral(c.summary)}"
            for _, e in facts:
                sources.add_evidence(e)
                label = f"C{len(labels) + len(own) + 1}"
                block = Block(sources.by_id[e.chunk_id], [e.quote])
                addition = "\n" + block_text(label, block)
                if tokens(text + addition) > self._settings.context_tokens:
                    break
                text += addition
                own[label] = block
            if not own:
                continue
            if current and size + tokens(text) > self._settings.context_tokens:
                batches.append(current)
                current, size = "", 0
                if len(batches) == MAX_MAP_CALLS:
                    break
            labels.update(own)
            current += ("\n\n" if current else "") + text
            size += tokens(text)
        if current:
            batches.append(current)
        return batches

    def _reduce(self, draft: Draft, findings: list[tuple[str, str, list[tuple[str, str]]]]) -> None:
        labels = {f"P{i}": f for i, f in enumerate(findings, 1)}
        body = "\n".join(f"[{label}] ({kind}) {neutral(text)}" for label, (text, kind, _) in labels.items())
        user = f"{fenced(body)}\n\nQuestion: {draft.result.question}"
        prompt = self._prompts["global_reduce"]
        data = self._llm.complete_json(
            task="global_reduce", system=prompt.system, user=user, schema=prompt.schema, tier="medium"
        ).data
        for claim in data["claims"][:MAX_CLAIMS] if data["answerable"] else []:
            used = [labels.get(label.strip(" []")) for label in dict.fromkeys(claim["findings"])]
            if not used or None in used:
                draft.dropped += 1
                continue
            combined = len(used) > 1 or any(f[1] == "inferred" for f in used if f)
            kind = "inferred" if combined or claim["kind"] == "inferred" else "explicit"
            draft.add(clean_claim(claim["text"]), kind, [c for f in used if f for c in f[2]])


def block_text(label: str, block: Block) -> str:
    s = block.source
    where = ", ".join(filter(None, [" ".join(s.document_title.split())[:120], f"page {s.page}" if s.page else ""]))
    return f"[{label}] Source: {neutral(where)}\n{neutral(block.text)}"


def evidence_text(labels: dict[str, Block], assertions: list[Assertion]) -> str:
    label_of = {b.source.chunk_id: label for label, b in labels.items()}
    parts = [block_text(label, block) for label, block in labels.items()]
    hints = [
        f"- {neutral(statement(a))} ({', '.join(sorted({label_of[e.chunk_id] for e in a.evidence if e.chunk_id in label_of}))})"
        for a in assertions
    ]
    return "\n\n".join(parts + (["Graph facts:\n" + "\n".join(hints)] if hints else []))
