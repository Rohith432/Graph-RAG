"""The LLM interface over plain HTTPS: one provider, JSON output only, no tools."""

from __future__ import annotations

import json
import logging
import random
import re
import time
from collections.abc import Callable
from typing import Any

import httpx
from jsonschema import Draft202012Validator

from ..config import Settings
from ..db import Database
from ..interfaces import Tier
from ..models import LLMResult, Usage
from . import ledger
from .providers import PROVIDERS, Reply

log = logging.getLogger(__name__)

TIERS: tuple[Tier, ...] = ("small", "medium", "large")
MAX_ATTEMPTS = 4  # per request, on 429 / 5xx / connection errors
MAX_WAIT_S = 30.0
# Reasoning tokens count against the output limit on current models, so the caller's limit alone could be used up by them.
REASONING_HEADROOM = 4000


class LLMError(RuntimeError):
    """Safe to show: carries the provider, a status and a variable name, never a key, prompt or reply text."""


class HttpLLM:
    def __init__(self, settings: Settings, db: Database, *, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):  # fmt: skip
        self.provider: str = settings.provider
        self._api = PROVIDERS[self.provider]
        secret = getattr(settings, f"{self.provider}_api_key")
        self._key = secret.get_secret_value().strip() if secret else ""
        if not self._key:
            raise LLMError(f"Provider '{self.provider}' needs an API key: set {self._api.key_field}.")
        if not (self._key.isascii() and self._key.isprintable()):
            raise LLMError(f"{self._api.key_field} contains characters that cannot be sent in a header.")
        defaults = ledger.CATALOG["tiers"][self.provider]
        self._models = {t: getattr(settings, f"model_{t}") or defaults.get(t, "") for t in TIERS}
        missing = [f"GRAPHRAG_MODEL_{t.upper()}" for t in TIERS if not self._models[t]]
        if missing:
            raise LLMError(f"Provider '{self.provider}' has no default models: set {', '.join(missing)}.")
        for model in set(self._models.values()):
            if ledger.CATALOG["models"][self.provider].get(model, {}).get("verified") is False:
                log.warning("Model id %s is a guess and may be rejected; override it with GRAPHRAG_MODEL_*.", model)
        self._db, self._sleep = db, sleep
        # Redirects stay off (httpx default), so the key only ever goes to the adapter's own host.
        self._http = httpx.Client(
            base_url=f"https://{self._api.host}", timeout=httpx.Timeout(120, connect=10), transport=transport
        )

    def model_for(self, tier: Tier) -> str:
        return self._models[tier]

    def complete_json(self, *, task: str, system: str, user: str, schema: dict[str, Any], tier: Tier,
                      max_output_tokens: int = 2000) -> LLMResult:  # fmt: skip
        model, limit, prompt = self.model_for(tier), max_output_tokens + REASONING_HEADROOM, user
        total: Usage | None = None
        retries = 0
        for attempt in range(2):
            path, headers, body = self._api.request(self._key, model, system, prompt, schema, limit)
            reply, resent = self._send(model, path, headers, body)
            retries += resent
            reply.usage.cost_usd = ledger.cost(reply.usage)
            ledger.record(self._db, task, reply.usage, resent + attempt)
            total = ledger.add(total, reply.usage) if total else reply.usage
            if reply.status == "refused":
                raise LLMError(f"{self.provider} declined the request.")
            data, problem = _parse(reply, schema)
            if problem is None:
                return LLMResult(data=data, usage=total, retries=retries + attempt)
            if reply.status == "truncated":
                limit *= 2
            prompt = (
                f"{user}\n\nYour previous reply was rejected: {problem}. Reply with JSON that matches the schema, nothing else."
            )
        raise LLMError(f"{self.provider} returned invalid JSON twice ({problem}).")

    def _send(self, model: str, path: str, headers: dict[str, str], body: dict[str, Any]) -> tuple[Reply, int]:
        for attempt in range(MAX_ATTEMPTS):
            wait = min(MAX_WAIT_S, 2**attempt * random.uniform(0.5, 1))
            try:
                response = self._http.post(path, headers=headers, json=body)
            except httpx.HTTPError as e:
                # "from None": the original exception holds the request, and with it the key and the prompt.
                failure = type(e).__name__
                if not isinstance(e, httpx.TransportError):
                    raise LLMError(f"{self.provider} request failed: {failure}.") from None
            else:
                if response.status_code == 200:
                    return self._read(model, response), attempt
                failure = f"HTTP {response.status_code}"
                if response.status_code != 429 and response.status_code < 500:
                    raise LLMError(f"{self.provider} request failed: {failure}.")
                asked = _retry_after(response)
                if asked is not None:
                    if asked > MAX_WAIT_S:
                        raise LLMError(f"{self.provider} request failed: {failure}, retry after {asked:.0f} s.")
                    wait = max(wait, asked)
            if attempt < MAX_ATTEMPTS - 1:
                self._sleep(wait)
        raise LLMError(f"{self.provider} request failed after {MAX_ATTEMPTS} attempts: {failure}.")

    def _read(self, model: str, response: httpx.Response) -> Reply:
        try:
            body = response.json()
            if "error" in body and body["error"]:  # OpenRouter can report an upstream failure with status 200
                raise LLMError(f"{self.provider} reported an error in a successful response.")
            return self._api.reply(model, body)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError):
            raise LLMError(f"{self.provider} sent a response this client does not understand.") from None


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after", "")
    return float(value) if re.fullmatch(r"\d+(\.\d+)?", value) else None  # the HTTP-date form falls back to backoff


def _parse(reply: Reply, schema: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """(data, problem). The problem names a place and a rule, never the offending value."""
    if reply.status == "truncated":
        return {}, "it was cut off at the output limit"
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", reply.text)
    try:
        data = json.loads(text)
    except ValueError:
        return {}, "it was not valid JSON"
    error = next(iter(Draft202012Validator(schema).iter_errors(data)), None)
    if error is not None:
        # Keys that are not in the schema come from the model and may hold document text.
        known = json.dumps(schema)
        where = "/".join(p if isinstance(p, str) and json.dumps(p) in known else "*" for p in error.absolute_path) or "top level"
        return {}, f"schema rule '{error.validator}' failed at {where}"
    if not isinstance(data, dict):
        return {}, "it was not a JSON object"
    return data, None
