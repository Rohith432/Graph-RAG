"""Errors as RFC 9457 `application/problem+json`: {type, title, status, detail}, plus `errors` for invalid requests.

Integration (server.py): call `install(app)` once, after creating the FastAPI app. It handles errors raised by routes and
routing, and describes them in the OpenAPI document. A handler cannot see responses that middleware outside the app sends:
the guard in security/middleware.py has to return `response(status, detail)` from here itself.

`type` is always "about:blank", so `title` is the HTTP status phrase; `detail` is the message to show. Nothing from the
request is repeated back: it may be document text, a question or a key.
"""

from __future__ import annotations

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

MEDIA_TYPE = "application/problem+json"
# Pydantic writes the rejected value into the messages of these errors.
_ECHOING = {"value_error", "assertion_error", "union_tag_invalid"}

_SCHEMA = {
    "type": "object",
    "required": ["type", "title", "status", "detail"],
    "properties": {
        "type": {"type": "string"},
        "title": {"type": "string"},
        "status": {"type": "integer"},
        "detail": {"type": "string"},
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["field", "message"],
                "properties": {"field": {"type": "string"}, "message": {"type": "string"}},
            },
        },
    },
}
_CONTENT = {MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/Problem"}}}


def response(
    status: int, detail: str, errors: list[dict[str, str]] | None = None, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"type": "about:blank", "title": HTTPStatus(status).phrase, "status": status, "detail": detail}
    if errors is not None:
        body["errors"] = errors
    return JSONResponse(body, status, headers, media_type=MEDIA_TYPE)


async def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return response(exc.status_code, str(exc.detail), headers=exc.headers)


async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = []
    for error in exc.errors():
        location = list(error["loc"][1:])  # the first part says body, query or path
        if error["type"] == "extra_forbidden":
            location = location[:-1]  # the name of an unknown field is the sender's own text
        elif error["type"] == "json_invalid":
            location = []  # a character position, not a field
        field = ".".join(str(part) for part in location) or "request"
        message = "Invalid value" if error["type"] in _ECHOING else error["msg"]
        errors.append({"field": field, "message": message})
    detail = "; ".join(f"{e['field']}: {e['message']}" for e in errors)
    return response(422, detail[:500], errors[:20])


def _describe(schema: dict[str, Any]) -> dict[str, Any]:
    """FastAPI documents its own error body and no token; say what this app really does."""
    components = schema.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    schemas["Problem"] = _SCHEMA
    components["securitySchemes"] = {"token": {"type": "apiKey", "in": "header", "name": "X-GraphRAG-Token"}}
    for path, operations in schema["paths"].items():
        for operation in operations.values():
            responses = operation["responses"]
            if "422" in responses:
                responses["422"] = {"description": "Invalid request", "content": _CONTENT}
            responses["default"] = {"description": "Error", "content": _CONTENT}
            if path != "/api/health":
                operation["security"] = [{"token": []}]
    return schema


def install(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid)
    generate = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            _describe(generate())  # generate() keeps the dict it returns, so editing it in place is enough
        return app.openapi_schema

    app.openapi = openapi
