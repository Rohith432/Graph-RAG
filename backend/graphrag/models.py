"""Shared data contracts. Every module exchanges these types and nothing else."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- ingestion ----------
class Block(Model):
    """One structural unit of a parsed document (paragraph, heading, table, code, slide...)."""

    text: str
    kind: Literal["text", "heading", "table", "code", "list", "ocr"] = "text"
    page: int | None = None  # 1-based page / slide / sheet number
    section: str | None = None  # heading path or sheet name


class ParsedDocument(Model):
    title: str
    media_type: str
    blocks: list[Block]
    metadata: dict[str, Any] = Field(default_factory=dict)  # author, doc_date (ISO), pages...
    parser: str
    parser_version: str
    warnings: list[str] = Field(default_factory=list)


class Chunk(Model):
    id: str
    document_id: str
    ordinal: int
    text: str
    sha256: str
    page: int | None = None
    page_end: int | None = None
    section: str | None = None
    kind: str = "text"
    token_count: int = 0


# ---------- extraction (raw, per chunk; cached by chunk content) ----------
class RawEntity(Model):
    name: str  # surface form exactly as in the chunk
    type: str  # an ontology.ENTITY_TYPES value
    start: int  # chunk.text[start:end] == name
    end: int
    confidence: float = 0.5


class RawAlias(Model):
    """The text itself says alias == name, e.g. 'Long Name (LN)' or 'LN, formerly Old Name'."""

    name: str
    alias: str
    quote: str


class EntityExtraction(Model):
    entities: list[RawEntity] = Field(default_factory=list)
    aliases: list[RawAlias] = Field(default_factory=list)
    extractor: str
    rejected: int = 0  # items dropped by validation


class RawRelation(Model):
    source: str  # a RawEntity.name from the same chunk
    source_type: str
    relation: str  # an ontology.RELATIONS key
    raw_predicate: str  # words used in the text
    target: str | None = None  # a RawEntity.name, or None when literal is set
    target_type: str | None = None
    literal: str | None = None  # ISO date / year for *_ON relations
    quote: str  # verbatim substring of the chunk that states the relation
    start: int  # chunk.text[start:end] == quote
    end: int
    polarity: Literal["positive", "negative"] = "positive"
    role: str | None = None
    valid_from: str | None = None  # ISO year / year-month / date, only if the text says so
    valid_to: str | None = None
    confidence: float = 0.5
    title_endpoint: Literal["source", "target"] | None = None  # this name comes from the document title, not from the chunk


class RelationExtraction(Model):
    relations: list[RawRelation] = Field(default_factory=list)
    extractor: str
    rejected: int = 0


# ---------- graph ----------
class Entity(Model):
    id: str
    type: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    mention_count: int = 0
    document_count: int = 0
    degree: int = 0
    community_id: str | None = None


class Evidence(Model):
    id: str
    assertion_id: str
    document_id: str
    document_title: str
    chunk_id: str
    page: int | None = None
    section: str | None = None
    quote: str
    confidence: float
    extractor: str
    origin: Literal["text", "title"] = "text"  # "title": the quote says "we" or the like, and the document title says who that is


class Assertion(Model):
    """One relationship. Support is counted in distinct documents."""

    id: str
    subject_id: str
    subject: str
    relation: str
    raw_predicate: str
    object_id: str | None = None
    object: str  # entity name or literal value
    literal: bool = False
    polarity: str = "positive"
    role: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    status: Literal["active", "disputed", "superseded"] = "active"
    confidence: float = 0.5
    support: int = 1
    evidence: list[Evidence] = Field(default_factory=list)


class Conflict(Model):
    id: str
    kind: str  # functional | inverse_functional | polarity
    reason: str
    assertions: list[Assertion]


class Community(Model):
    id: str
    level: int
    parent_id: str | None = None
    title: str
    summary: str
    summary_kind: Literal["extractive", "llm"] = "extractive"
    entity_ids: list[str]
    evidence_ids: list[str] = Field(default_factory=list)
    size: int = 0


# ---------- retrieval ----------
Mode = Literal["auto", "local", "global", "multi_hop", "hybrid", "vector", "keyword"]


class ScoredChunk(Model):
    chunk: Chunk
    document_title: str
    score: float
    sources: dict[str, int] = Field(default_factory=dict)  # leg name -> rank in that leg


class GraphPath(Model):
    entity_ids: list[str]
    entities: list[str]
    assertions: list[Assertion]  # len == len(entities) - 1, each with evidence
    score: float


class LinkedEntity(Model):
    entity: Entity
    matched_text: str
    method: Literal["exact", "alias", "fuzzy", "embedding"]
    score: float


class TraceStep(Model):
    stage: str
    ms: float
    cache_hit: bool | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class RetrievalResult(Model):
    question: str
    mode: str  # the mode actually used (never "auto")
    alternatives: list[str] = Field(default_factory=list)  # other wordings of the question that were searched too
    entities: list[LinkedEntity] = Field(default_factory=list)
    chunks: list[ScoredChunk] = Field(default_factory=list)
    assertions: list[Assertion] = Field(default_factory=list)
    paths: list[GraphPath] = Field(default_factory=list)
    communities: list[Community] = Field(default_factory=list)
    top_dense_score: float | None = None  # cosine, used for abstention
    term_coverage: float | None = None  # share of question content words in the top chunks
    trace: list[TraceStep] = Field(default_factory=list)


# ---------- generation ----------
class Citation(Model):
    n: int  # [n] marker in the answer text
    document_id: str
    document_title: str
    chunk_id: str
    page: int | None = None
    section: str | None = None
    quote: str  # verbatim substring of the cited chunk


class Claim(Model):
    text: str
    kind: Literal["explicit", "inferred"]
    citations: list[int]


class Answer(Model):
    question: str
    text: str
    abstained: bool = False
    abstain_reason: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    generator: str  # "offline-extractive" or "<provider>:<model>"
    dropped_claims: int = 0  # claims removed because a citation failed validation


class Usage(Model):
    provider: str
    model: str
    input_tokens: int = 0  # uncached input
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None  # None when the price is unknown


class LLMResult(Model):
    data: dict[str, Any]  # parsed and schema-checked JSON
    usage: Usage
    retries: int = 0


# ---------- conversation ----------
Gate = Literal["question", "small_talk", "app_help", "remember", "recall", "forget", "feedback"]
Route = Literal["lookup", "multi_hop", "overview", "list"]


class Intent(Model):
    """What the message asks for. A hint for cost and quality: it never grants access or skips a check."""

    gate: Gate = "question"
    route: Route = "lookup"  # only meaningful when gate == "question"
    needs_history: bool = False  # cannot be understood without earlier turns
    comparison: bool = False
    temporal: bool = False
    score: float = 0.0  # classifier score, NOT a probability
    margin: float = 0.0  # distance to the runner-up
    source: Literal["rule", "model", "llm", "default"] = "default"
    reason: str = ""  # short rule or model name for the trace, never message text


class UserFact(Model):
    """Something the user explicitly asked to remember. Shown as 'You told me', never as document evidence."""

    id: str
    text: str
    created_at: str
    expires_at: str | None = None


class Rewrite(Model):
    """Used for retrieval only. `original` is always kept and shown when `changed`."""

    original: str
    standalone: str
    changed: bool = False
    method: Literal["none", "rules", "focus", "llm"] = "none"  # "rules": spelling and wording only
    carried: list[str] = Field(default_factory=list)  # names added from earlier turns
    used_facts: list[str] = Field(default_factory=list)  # UserFact ids
    clarify: str | None = None  # a question to ask instead of searching, when a reference cannot be resolved
    options: list[str] = Field(default_factory=list)  # names offered by `clarify`, at most 3


class Turn(Model):
    id: str
    conversation_id: str
    ordinal: int
    question: str
    standalone: str
    intent: Intent
    rewrite: Rewrite | None = None  # None when the reader may no longer see it
    focus: list[str] = Field(default_factory=list)  # entity ids in focus after this turn, most recent first
    document_ids: list[str] = Field(default_factory=list)  # every document the stored answer rests on
    answer: Answer | None = None  # None once withheld
    withheld: Literal["deleted", "no_access"] | None = None
    created_at: str


class Conversation(Model):
    id: str
    title: str
    created_at: str
    updated_at: str
    turn_count: int = 0


class TurnInfo(Model):
    conversation_id: str
    turn_id: str
    ordinal: int
    intent: Intent
    rewrite: Rewrite


class Understanding(Model):
    """What was searched for instead of the typed words. The typed question is kept and shown."""

    original: str
    question: str  # spelling repaired, wrapping words off, short forms filled in
    corrections: list[tuple[str, str]] = Field(default_factory=list)  # (typed, read as)
    alternatives: list[str] = Field(default_factory=list)  # also searched, with less weight
    method: Literal["none", "rules", "llm"] = "none"


class QueryResponse(Model):
    answer: Answer
    retrieval: RetrievalResult
    trace: list[TraceStep]
    usage: list[Usage] = Field(default_factory=list)
    answer_cache_hit: bool = False
    total_ms: float = 0.0
    intent: Intent | None = None
    understanding: Understanding | None = None
    turn: TurnInfo | None = None  # set when the question belongs to a conversation


class Principal(Model):
    name: str
    groups: frozenset[str]
    is_admin: bool = False

    @property
    def scope_key(self) -> str:
        return "|".join(sorted(self.groups))
