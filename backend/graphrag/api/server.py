"""Routes. The guard has already checked Host, Origin and token; each route applies the reader's groups.

Annotations are evaluated here (no __future__ import) because some dependencies are local to _routes."""

from collections.abc import Iterable
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from .. import ontology
from ..app import Services
from ..conversation.service import UnknownConversation
from ..jobs import Job
from ..llm import LLMError, usage_report
from ..llm.client import TIERS
from ..models import Assertion, Conversation, Mode, Principal, QueryResponse, UserFact
from ..security.audit import audit
from ..security.middleware import MAX_FILES, Guard
from ..security.principals import Principals
from . import problems, queries

VERSION = version("graphrag-local")
DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    mode: Mode = "auto"
    top_k: int | None = Field(None, ge=1, le=50)
    use_cache: bool = True
    conversation_id: str | None = Field(None, max_length=64)


def _text(longest: int, shortest: int = 1) -> Any:
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=shortest, max_length=longest)]


class NewConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: _text(200, 0) = ""


class ConversationTitle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: _text(200, 0)  # an empty one goes back to the first question


class NewFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: _text(500)


def _principal(request: Request) -> Principal:
    return request.state.principal


def _admin(request: Request) -> Principal:
    if not request.state.principal.is_admin:
        raise HTTPException(403, "Only an administrator can do this")
    return request.state.principal


Reader = Annotated[Principal, Depends(_principal)]
Admin = Annotated[Principal, Depends(_admin)]


def _names(value: str) -> set[str]:
    return {part.strip() for part in value.split(",") if part.strip()}


def _found(value: Any, what: str) -> Any:
    if value is None:
        raise HTTPException(404, f"{what} not found")
    return value


def _routes(services: Services) -> APIRouter:
    router = APIRouter(prefix="/api")
    settings, db, graph, jobs = services.settings, services.db, services.graph, services.jobs
    counted: dict[str, tuple[int, dict[str, int]]] = {}  # scope -> (index version, counts)

    @router.get("/health")
    def health():
        return {"status": "ok", "version": VERSION}

    @router.get("/meta")
    def meta(who: Reader):
        index_version = db.index_version()
        cached = counted.get(who.scope_key)
        if not cached or cached[0] != index_version:
            cached = counted[who.scope_key] = (index_version, queries.counts(db, graph, who.groups))
        return {
            "provider": settings.provider,
            "models": {tier: services.llm.model_for(tier) for tier in TIERS} if services.llm else {},
            "embedder": services.embedder.name,
            "entity_types": ontology.ENTITY_TYPES,
            "relations": [
                {"name": r.name, "description": r.description, "functional": r.functional, "symmetric": r.symmetric}
                for r in ontology.RELATIONS.values()
            ],
            "index_version": index_version,
            "principal": {"name": who.name, "groups": sorted(who.groups), "is_admin": who.is_admin},
            "counts": cached[1],
            "conversation_days": settings.conversation_days,
            "sends_text_to_cloud": services.llm is not None or settings.embedder == "openai",
        }

    # ---------- documents and jobs ----------
    def shown(who: Principal, found: list[Job]) -> list[Job]:
        """Graph totals, cache hits and timings cover the whole corpus: they would tell an uploader that a name or a text
        is already in a document of a group they are not in."""
        keys = ("timings_ms", "cache_hits", "counts") if queries.sees_everything(db, who.groups) else ("counts",)
        return [job.model_copy(update={"detail": {k: job.detail[k] for k in keys if k in job.detail}}) for job in found]

    @router.post("/documents", status_code=202)
    def upload(who: Reader, files: Annotated[list[UploadFile], File()], access_group: Annotated[str, Form()] = "default"):
        if access_group not in who.groups:
            raise HTTPException(403, "You are not a member of this access group")
        if len(files) > MAX_FILES:
            raise HTTPException(422, f"Upload at most {MAX_FILES} files at a time")
        received: list[Job] = []
        for file in files:
            job = services.pipeline.receive(file.file, file.filename or "", who.name, access_group)
            received.append(job if job.status == "failed" else jobs.enqueue(job))
        accepted = sum(job.status != "failed" for job in received)
        audit(db, who.name, "document.upload", outcome="ok" if accepted else "refused", count=accepted)
        if not accepted:
            too_large = (files[0].size or 0) > settings.max_upload_mb * 1024 * 1024
            raise HTTPException(413 if too_large else 415, received[0].error)
        return {"jobs": received}

    @router.get("/documents")
    def documents(who: Reader, q: str = ""):
        return {"documents": queries.documents(db, who.groups, q)}

    def visible_document(document_id: str, who: Reader) -> dict[str, Any]:
        return _found(queries.document(db, who.groups, document_id), "Document")

    Document = Annotated[dict[str, Any], Depends(visible_document)]

    @router.get("/documents/{document_id}")
    def document(doc: Document):
        return {"document": doc, "chunks": queries.chunks(db, doc["id"])}

    @router.get("/documents/{document_id}/deletion-preview")
    def deletion_preview(doc: Document, who: Reader):
        return queries.deletion_preview(db, who.groups, doc["id"])

    @router.delete("/documents/{document_id}")
    def delete_document(doc: Document, who: Reader):
        """Runs now rather than behind a long ingestion, so that the text is gone when this returns."""
        fields = {"document_id": doc["id"], "filename": doc["filename"], "status": "running", "stage": "delete"}
        job = jobs.run(jobs.store.create("delete", who.name, doc["access_group"], **fields))
        audit(db, who.name, "document.delete", doc["id"], job.status)
        return {"job": shown(who, [job])[0].model_copy(update={"filename": doc["filename"]})}  # the stored row no longer has it

    @router.post("/documents/{document_id}/reindex", status_code=202)
    def reindex(doc: Document, who: Reader):
        job = jobs.submit("reindex", who.name, doc["access_group"], document_id=doc["id"], filename=doc["filename"])
        audit(db, who.name, "document.reindex", doc["id"])
        return {"job": job}

    @router.get("/jobs")
    def list_jobs(who: Reader, active: bool = False):
        return {"jobs": shown(who, jobs.store.list(who.groups, active))}

    @router.get("/chunks/{chunk_id}")
    def chunk(chunk_id: str, who: Reader):
        return _found(queries.chunk(db, who.groups, chunk_id), "Chunk")

    # ---------- graph ----------
    @router.get("/graph")
    def whole_graph(
        who: Reader, types: str = "", relations: str = "", community: str | None = None,
        limit: Annotated[int, Query(ge=1, le=2000)] = 300,
    ):  # fmt: skip
        return queries.graph_view(graph, who.groups, _names(types), _names(relations), community, limit)

    @router.get("/graph/neighborhood/{entity_id}")
    def neighborhood(
        entity_id: str,
        who: Reader,
        depth: Annotated[int, Query(ge=1, le=3)] = 1,
        limit: Annotated[int, Query(ge=1, le=1000)] = 150,
    ):
        _found(graph.entity(entity_id, who.groups), "Entity")
        return graph.neighborhood(entity_id, who.groups, depth, limit)

    @router.get("/entities")
    def entities(who: Reader, q: str = "", type: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 50):
        return {"entities": graph.search_entities(q, who.groups, type or None, limit)}

    @router.get("/entities/{entity_id}")
    def entity(entity_id: str, who: Reader):
        return {
            "entity": _found(graph.entity(entity_id, who.groups), "Entity"),
            "mentions": graph.mentions(entity_id, who.groups),
            "assertions": graph.assertions(who.groups, entity_ids={entity_id}),
            "possible_same_as": graph.possible_same_as(entity_id, who.groups),
        }

    @router.get("/assertions/{assertion_id}")
    def assertion(assertion_id: str, who: Reader) -> Assertion:
        return _found(next(iter(graph.assertions(who.groups, ids={assertion_id})), None), "Relationship")

    @router.get("/conflicts")
    def conflicts(who: Reader):
        return {"conflicts": graph.conflicts(who.groups)}

    @router.get("/communities")
    def communities(who: Reader, level: int | None = None):
        return {"communities": graph.communities(who.groups, level)}

    # ---------- questions ----------
    @router.post("/query")
    def query(body: QueryRequest, who: Reader) -> QueryResponse:
        try:
            response = services.chat.ask(body.question, who, body.conversation_id, body.mode, body.top_k, body.use_cache)
        except UnknownConversation:
            raise HTTPException(404, "Conversation not found") from None
        except LLMError as exc:  # its messages are written to be shown
            audit(db, who.name, "query", outcome="failed")
            raise HTTPException(502, str(exc)) from None
        outcome = "abstained" if response.answer.abstained else "ok"
        audit(db, who.name, "query", outcome=outcome, count=len(response.answer.citations))
        return response

    # ---------- conversations and facts: the store returns only the caller's own ----------
    conversations = services.conversations

    @router.get("/conversations")
    def list_conversations(who: Reader):
        return {"conversations": conversations.list(who)}

    @router.post("/conversations", status_code=201)
    def create_conversation(body: NewConversation, who: Reader) -> Conversation:
        created = conversations.create(who, body.title)
        audit(db, who.name, "conversation.create", created.id)
        return created

    @router.delete("/conversations")
    def delete_all_conversations(who: Reader):
        removed = services.chat.delete_all(who)
        audit(db, who.name, "conversation.delete_all", count=removed)
        return {"removed": removed}

    @router.get("/conversations/export")
    def export_conversations(who: Reader):
        audit(db, who.name, "conversation.export")
        return JSONResponse(
            jsonable_encoder(conversations.export(who)),
            headers={"Content-Disposition": 'attachment; filename="graphrag-conversations.json"'},
        )

    @router.get("/conversations/{conversation_id}")
    def conversation(conversation_id: str, who: Reader):
        found = _found(conversations.get(who, conversation_id), "Conversation")
        return {"conversation": found, "turns": conversations.turns(who, conversation_id)}

    @router.patch("/conversations/{conversation_id}")
    def rename_conversation(conversation_id: str, body: ConversationTitle, who: Reader) -> Conversation:
        renamed = _found(conversations.rename(who, conversation_id, body.title), "Conversation")
        audit(db, who.name, "conversation.rename", renamed.id)
        return renamed

    @router.delete("/conversations/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: str, who: Reader):
        _found(services.chat.delete(who, conversation_id) or None, "Conversation")
        audit(db, who.name, "conversation.delete", conversation_id)
        return Response(status_code=204)

    @router.get("/memory")
    def memory(who: Reader):
        return {"facts": conversations.facts(who)}

    @router.post("/memory", status_code=201)
    def remember(body: NewFact, who: Reader) -> UserFact:
        try:
            fact = conversations.add_fact(who, body.text)
        except ValueError as exc:  # the limit on facts; written to be shown
            raise HTTPException(409, str(exc)) from None
        audit(db, who.name, "memory.add", fact.id)
        return fact

    @router.delete("/memory/{fact_id}", status_code=204)
    def forget(fact_id: str, who: Reader):
        _found(services.chat.delete_fact(who, fact_id) or None, "Fact")
        audit(db, who.name, "memory.delete", fact_id)
        return Response(status_code=204)

    # ---------- cache and usage ----------
    @router.get("/cache/stats")
    def cache_stats(who: Admin):
        return services.cache.stats()

    @router.get("/cache/entries")
    def cache_entries(who: Admin, stage: str | None = None, limit: Annotated[int, Query(ge=1, le=1000)] = 100):
        return {"entries": services.cache.entries(stage or None, limit)}

    @router.delete("/cache")
    def clear_cache(who: Admin, stage: str | None = None):
        removed = services.cache.clear(stage or None)
        audit(db, who.name, "cache.clear", count=removed)
        return {"removed": removed}

    @router.get("/usage")
    def usage(who: Admin):
        return usage_report(db)

    return router


class _WebPage(StaticFiles):
    """Built files; any other page path gets index.html, because the page does its own routing."""

    async def get_response(self, path: str, scope):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found")
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or "." in Path(path).name:
                raise
            return await super().get_response("index.html", scope)


def create_app(services: Services, dist: Path = DIST, extra_ports: Iterable[int] = ()) -> FastAPI:
    """extra_ports: loopback ports the page may also be served from (the Vite development server)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        services.pipeline.sweep_files()
        services.pipeline.expire()
        services.jobs.start()
        yield
        services.jobs.stop()

    # The interactive docs load scripts from a CDN, which the content security policy rightly blocks.
    app = FastAPI(
        title="GraphRAG", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json"
    )
    problems.install(app)
    app.include_router(_routes(services))
    if dist.is_dir():
        app.mount("/", _WebPage(directory=dist, html=True))
    settings = services.settings
    app.add_middleware(
        Guard,
        principals=Principals(services.db),
        ports=[settings.port, *extra_ports],
        max_upload_mb=settings.max_upload_mb,
        respond=problems.response,
    )
    return app
