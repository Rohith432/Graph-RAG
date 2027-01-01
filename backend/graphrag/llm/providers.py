"""Request and response shapes of each provider. Pure functions of their input: no I/O, no secrets in errors.

UNTESTED AGAINST THE LIVE SERVICES: written from the documentation pages named on each adapter; no key was available.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from ..models import Usage
from .ledger import CATALOG


@dataclass(frozen=True)
class Reply:
    text: str
    status: str  # "ok" | "truncated" | "refused"
    usage: Usage


_KEYWORDS = {
    "type", "properties", "required", "additionalProperties", "items", "enum", "const", "anyOf", "$ref", "$defs", "description",
}  # fmt: skip


def wire_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The common subset the providers accept. Dropped keywords (lengths, patterns...) are still checked locally."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key not in _KEYWORDS:
            continue
        if key in ("properties", "$defs"):
            value = {name: wire_schema(sub) for name, sub in value.items()}
        elif key == "anyOf":
            value = [wire_schema(sub) for sub in value]
        elif key == "items" or (key == "additionalProperties" and isinstance(value, dict)):
            value = wire_schema(value)
        out[key] = value
    if "properties" in out:
        out.setdefault("additionalProperties", False)
    return out


def _is_strict(schema: Any) -> bool:
    """OpenAI's strict mode wants every property required and additionalProperties false on every object."""
    if isinstance(schema, list):
        return all(map(_is_strict, schema))
    if not isinstance(schema, dict):
        return True
    if schema.get("type") == "object" and (
        schema.get("additionalProperties") is not False or set(schema.get("required", ())) != set(schema.get("properties", ()))
    ):
        return False
    return all(_is_strict(v) for v in schema.values())


def _count(data: Any, *path: str) -> int:
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, int) else 0


class Anthropic:
    """Messages API.

    platform.claude.com/docs/en/build-with-claude/structured-outputs and .../prompt-caching, both read 2027-01-01.
    JSON schema goes in output_config.format; the system block needs an explicit cache_control mark;
    usage.input_tokens already excludes cached reads and writes.
    """

    name, host, key_field = "anthropic", "api.anthropic.com", "ANTHROPIC_API_KEY"

    def request(self, key: str, model: str, system: str, user: str, schema: dict[str, Any], limit: int):
        return (
            "/v1/messages",
            {"x-api-key": key, "anthropic-version": "2026-10-21"},
            {
                "model": model,
                "max_tokens": limit,
                "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                "messages": [{"role": "user", "content": user}],
                "output_config": {"format": {"type": "json_schema", "schema": wire_schema(schema)}},
            },
        )

    def reply(self, model: str, body: dict[str, Any]) -> Reply:
        u = body.get("usage")
        usage = Usage(
            provider=self.name,
            model=model,
            input_tokens=_count(u, "input_tokens"),
            cached_tokens=_count(u, "cache_read_input_tokens"),
            cache_write_tokens=_count(u, "cache_creation_input_tokens"),
            output_tokens=_count(u, "output_tokens"),
        )
        text = "".join(b.get("text", "") for b in body.get("content") or [] if b.get("type") == "text")
        status = {"refusal": "refused", "max_tokens": "truncated"}.get(body.get("stop_reason"), "ok")
        return Reply(text, status, usage)


class Responses:
    """OpenAI Responses API, also spoken by xAI.

    OpenAI: developers.openai.com/api/docs/guides/structured-outputs (copy of 2026-12-31) and .../prompt-caching (copy of
    2026-12-30). Explicit cache mode marks the end of the stable prefix, so the question is not written to the cache
    (writes cost 1.25x). Only sent to models in models.json with a write price: older models do not know the field.
    xAI: docs.grok.com/developers/model-capabilities/text/structured-outputs (page dated 2026-12-30); caching is automatic
    and prompt_cache_key improves routing (R6).
    input_tokens is taken to include cached and written tokens: inferred from OpenAI's worked example, not stated there.
    store=false: do not keep responses on the provider's side (from general knowledge of the API, not from those pages).
    """

    def __init__(self, name: str, host: str, key_field: str):
        self.name, self.host, self.key_field = name, host, key_field

    def request(self, key: str, model: str, system: str, user: str, schema: dict[str, Any], limit: int):
        wire = wire_schema(schema)
        body: dict[str, Any] = {
            "model": model,
            "input": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "text": {"format": {"type": "json_schema", "name": "result", "schema": wire, "strict": _is_strict(wire)}},
            "max_output_tokens": limit,
            "store": False,
        }
        if self.name == "xai":
            body["prompt_cache_key"] = hashlib.sha256(system.encode()).hexdigest()[:32]
        elif CATALOG["models"][self.name].get(model, {}).get("cache_write"):
            body["prompt_cache_options"] = {"mode": "explicit"}
            mark = {"type": "input_text", "text": system, "prompt_cache_breakpoint": {"mode": "explicit"}}
            body["input"][0]["content"] = [mark]
        return "/v1/responses", {"Authorization": f"Bearer {key}"}, body

    def reply(self, model: str, body: dict[str, Any]) -> Reply:
        u = body.get("usage")
        cached = _count(u, "input_tokens_details", "cached_tokens")
        written = _count(u, "input_tokens_details", "cache_write_tokens")
        usage = Usage(
            provider=self.name,
            model=model,
            input_tokens=max(0, _count(u, "input_tokens") - cached - written),
            cached_tokens=cached,
            cache_write_tokens=written,
            output_tokens=_count(u, "output_tokens"),
        )
        parts = [p for item in body.get("output") or [] if item.get("type") == "message" for p in item.get("content") or []]
        text = "".join(p.get("text", "") for p in parts if p.get("type") == "output_text")
        status = "truncated" if body.get("status") == "incomplete" else "ok"
        if any(p.get("type") == "refusal" for p in parts):
            status = "refused"
        return Reply(text, status, usage)


class Gemini:
    """generateContent.

    ai.google.dev/gemini-api/docs/structured-output (page dated 2026-05-18) for generationConfig.responseFormat, and
    ai.google.dev/api/generate-content (copy of 2026-11-02) for systemInstruction and usageMetadata. Caching is implicit
    (prefix of 2048 to 4096 tokens, R6), so nothing is marked. promptTokenCount includes cached tokens; thoughts are counted
    apart from candidates (inferred from the documented definition of totalTokenCount).
    """

    name, host, key_field = "google", "generativelanguage.googleapis.com", "GOOGLE_API_KEY"

    def request(self, key: str, model: str, system: str, user: str, schema: dict[str, Any], limit: int):
        return (
            f"/v1beta/models/{quote(model, safe='')}:generateContent",
            {"x-goog-api-key": key},
            {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {
                    "maxOutputTokens": limit,
                    "responseFormat": {"text": {"mimeType": "application/json", "schema": wire_schema(schema)}},
                },
            },
        )

    def reply(self, model: str, body: dict[str, Any]) -> Reply:
        u = body.get("usageMetadata")
        cached = _count(u, "cachedContentTokenCount")
        usage = Usage(
            provider=self.name,
            model=model,
            input_tokens=max(0, _count(u, "promptTokenCount") - cached),
            cached_tokens=cached,
            output_tokens=_count(u, "candidatesTokenCount") + _count(u, "thoughtsTokenCount"),
        )
        first = (body.get("candidates") or [{}])[0]
        parts = (first.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        # No candidate at all means the prompt was blocked (promptFeedback).
        reason = first.get("finishReason", "BLOCKED")
        status = {"STOP": "ok", "MAX_TOKENS": "truncated"}.get(reason, "refused")
        return Reply(text, status, usage)


class OpenRouter:
    """Chat Completions.

    openrouter.ai/docs/guides/features/structured-outputs and .../best-practices/prompt-caching (copies of 2026-11-04, the
    second via R6). require_parameters sits under "provider" (the page names it but does not show its place). The
    cache_control mark matters for Anthropic upstreams only; response caching stays off.
    """

    name, host, key_field = "openrouter", "openrouter.ai", "OPENROUTER_API_KEY"

    def request(self, key: str, model: str, system: str, user: str, schema: dict[str, Any], limit: int):
        wire = wire_schema(schema)
        content: Any = system
        if model.startswith("anthropic/"):
            content = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        return (
            "/api/v1/chat/completions",
            {"Authorization": f"Bearer {key}"},
            {
                "model": model,
                "messages": [{"role": "system", "content": content}, {"role": "user", "content": user}],
                "max_tokens": limit,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "result", "strict": _is_strict(wire), "schema": wire},
                },
                "provider": {"require_parameters": True},
            },
        )

    def reply(self, model: str, body: dict[str, Any]) -> Reply:
        u = body.get("usage")
        cached = _count(u, "prompt_tokens_details", "cached_tokens")
        written = _count(u, "prompt_tokens_details", "cache_write_tokens")
        usage = Usage(
            provider=self.name,
            model=model,
            input_tokens=max(0, _count(u, "prompt_tokens") - cached - written),
            cached_tokens=cached,
            cache_write_tokens=written,
            output_tokens=_count(u, "completion_tokens"),
        )
        choice = (body.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        status = {"length": "truncated", "content_filter": "refused"}.get(choice.get("finish_reason"), "ok")
        if message.get("refusal"):
            status = "refused"
        return Reply(message.get("content") or "", status, usage)


PROVIDERS: dict[str, Any] = {
    "anthropic": Anthropic(),
    "openai": Responses("openai", "api.openai.com", "OPENAI_API_KEY"),
    "google": Gemini(),
    "xai": Responses("xai", "api.grok.com", "XAI_API_KEY"),
    "openrouter": OpenRouter(),
}
