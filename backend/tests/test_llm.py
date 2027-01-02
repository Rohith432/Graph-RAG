"""Providers against recorded-by-hand shapes from their documentation. Nothing here talks to a live service."""

import json
import logging

import httpx
import pytest
from graphrag.config import Settings
from graphrag.db import Database
from graphrag.llm import HttpLLM, LLMError, collect_usage, make_llm, usage_report
from graphrag.llm.ledger import cost
from graphrag.models import Usage

KEY = "sk-secret-123"
SYSTEM, USER = "stable rules", "private question"
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["x"],
    "properties": {"x": {"type": "string", "minLength": 2}},
}
MODELS = {"model_small": "vendor/s", "model_medium": "vendor/m", "model_large": "vendor/l"}


def anthropic(text, stop="end_turn"):
    usage = {"input_tokens": 10, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20, "output_tokens": 5}
    content = [{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": text}]
    return {"content": content, "stop_reason": stop, "usage": usage}


def responses(text, status="completed"):
    details = {"cached_tokens": 100, "cache_write_tokens": 20}
    message = {"type": "message", "content": [{"type": "output_text", "text": text}]}
    usage = {"input_tokens": 130, "input_tokens_details": details, "output_tokens": 5}
    return {"status": status, "output": [{"type": "reasoning"}, message], "usage": usage}


def xai(text):
    body = responses(text)
    body["usage"] = {"input_tokens": 110, "input_tokens_details": {"cached_tokens": 100}, "output_tokens": 5}
    return body


def gemini(text):
    usage = {"promptTokenCount": 110, "cachedContentTokenCount": 100, "candidatesTokenCount": 3, "thoughtsTokenCount": 2}
    parts = [{"text": "hm", "thought": True}, {"text": text}]
    return {"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}], "usageMetadata": usage}


def openrouter(text):
    usage = {
        "prompt_tokens": 130,
        "prompt_tokens_details": {"cached_tokens": 100, "cache_write_tokens": 20},
        "completion_tokens": 5,
    }
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}], "usage": usage}


CASES = {
    "anthropic": ("https://api.anthropic.com/v1/messages", anthropic, 20),
    "openai": ("https://api.openai.com/v1/responses", responses, 20),
    "google": ("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent", gemini, 0),
    "xai": ("https://api.grok.com/v1/responses", xai, 0),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", openrouter, 20),
}


@pytest.fixture
def make(tmp_path):
    db = Database(tmp_path / "t.db")

    def build(provider, *answers):
        """answers: (status, body[, headers]) or an exception, one per request."""
        queue, sent, slept = list(answers), [], []

        def handle(request):
            sent.append(request)
            a = queue.pop(0)
            if isinstance(a, Exception):
                raise a
            return httpx.Response(a[0], json=a[1], headers=a[2] if len(a) > 2 else {})

        models = MODELS if provider == "openrouter" else {}
        settings = Settings(_env_file=None, provider=provider, **{f"{provider.upper()}_API_KEY": KEY}, **models)
        return HttpLLM(settings, db, transport=httpx.MockTransport(handle), sleep=slept.append), sent, slept, db

    return build


def ask(llm):
    return llm.complete_json(task="t", system=SYSTEM, user=USER, schema=SCHEMA, tier="medium")


@pytest.mark.parametrize("provider", CASES)
def test_request_and_usage_shape(make, provider):
    url, reply, written = CASES[provider]
    llm, sent, _, db = make(provider, (200, reply('{"x": "ok"}')))
    result = ask(llm)
    assert result.data == {"x": "ok"}
    assert str(sent[0].url) == url
    u = result.usage
    assert (u.input_tokens, u.cached_tokens, u.cache_write_tokens, u.output_tokens) == (10, 100, written, 5)
    raw = sent[0].content.decode()
    assert KEY not in raw and KEY not in str(sent[0].url)
    assert "tools" not in json.loads(raw)
    assert raw.index(SYSTEM) < raw.index(USER)
    assert "minLength" not in raw  # checked locally instead
    assert usage_report(db)["totals"]["calls"] == 1


def test_cache_marks_and_schema_fields(make):
    def body(provider):
        llm, sent, _, _ = make(provider, (200, CASES[provider][1]('{"x": "ok"}')))
        ask(llm)
        return json.loads(sent[0].content)

    a = body("anthropic")
    assert a["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert a["output_config"]["format"]["type"] == "json_schema"
    o = body("openai")
    assert o["input"][0]["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"}
    assert o["text"]["format"]["strict"] is True and o["store"] is False
    assert "prompt_cache_options" not in body("xai") and "prompt_cache_key" in body("xai")
    assert body("google")["generationConfig"]["responseFormat"]["text"]["mimeType"] == "application/json"
    assert body("openrouter")["provider"] == {"require_parameters": True}


def test_invalid_json_is_retried_once_and_both_calls_are_billed(make):
    llm, sent, _, db = make("anthropic", (200, anthropic('{"x": "s"}')), (200, anthropic('{"x": "fine"}')))
    with collect_usage() as used:
        result = ask(llm)
    assert result.retries == 1 and result.usage.output_tokens == 10 and len(used) == 2
    assert "minLength" in json.loads(sent[1].content)["messages"][0]["content"]
    report = usage_report(db)
    assert report["totals"]["calls"] == 2 and report["totals"]["cost_usd"] == pytest.approx(result.usage.cost_usd)
    assert [r["retries"] for r in report["recent"]] == [1, 0]


def test_invalid_twice_fails_without_leaking_and_is_recorded(make):
    llm, sent, _, db = make("anthropic", *[(200, anthropic('{"leaked document text": 1}'))] * 2)
    with pytest.raises(LLMError) as e:
        ask(llm)
    assert "leaked" not in str(e.value) and len(sent) == 2
    assert usage_report(db)["totals"]["calls"] == 2


def test_truncated_reply_gets_more_room_and_refusal_is_final(make):
    llm, sent, _, _ = make("anthropic", (200, anthropic('{"x"', "max_tokens")), (200, anthropic('{"x": "ok"}')))
    ask(llm)
    first, second = (json.loads(r.content)["max_tokens"] for r in sent)
    assert second == 2 * first
    llm, sent, _, db = make("anthropic", (200, anthropic("", "refusal")))
    with pytest.raises(LLMError, match="declined"):
        ask(llm)
    assert len(sent) == 1


def test_backoff_honours_retry_after_and_is_bounded(make):
    llm, _, slept, _ = make("openai", (429, {}, {"retry-after": "7"}), (503, {}), (200, responses('{"x": "ok"}')))
    assert ask(llm).retries == 2
    assert slept[0] == 7 and 1 <= slept[1] <= 2
    llm, sent, slept, _ = make("openai", *[(500, {})] * 4)
    with pytest.raises(LLMError, match="after 4 attempts: HTTP 500"):
        ask(llm)
    assert len(sent) == 4 and len(slept) == 3
    llm, _, slept, _ = make("openai", (429, {}, {"retry-after": "3600"}))
    with pytest.raises(LLMError, match="3600"):
        ask(llm)
    assert not slept


def test_errors_and_logs_hold_no_key_prompt_or_body(make, caplog):
    caplog.set_level(logging.DEBUG)
    leak = {"error": {"message": f"bad key {KEY} for {USER}"}}
    for answers in (
        [(401, leak)],
        [httpx.ConnectError(f"{KEY} {USER}")] * 4,
        [(200, leak)],
        [(200, ["odd"])],
        [(302, {}, {"location": "https://evil.example"})],
    ):
        llm, sent, _, _ = make("openai", *answers)
        with pytest.raises(LLMError) as e:
            ask(llm)
        assert KEY not in str(e.value) and USER not in str(e.value)
        assert e.value.__suppress_context__ or e.value.__context__ is None
        assert all(r.url.host == "api.openai.com" for r in sent)
    assert KEY not in caplog.text and USER not in caplog.text


def test_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    db = Database(tmp_path / "t.db")
    assert make_llm(Settings(_env_file=None, provider="offline"), db) is None
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        make_llm(Settings(_env_file=None, provider="anthropic"), db)
    with pytest.raises(LLMError, match="GRAPHRAG_MODEL_MEDIUM"):
        make_llm(Settings(_env_file=None, provider="openrouter", OPENROUTER_API_KEY=KEY), db)
    llm = make_llm(Settings(_env_file=None, provider="anthropic", ANTHROPIC_API_KEY=KEY, model_medium="mine"), db)
    assert llm.model_for("medium") == "mine" and llm.model_for("small") == "claude-haiku-5-5"


def test_cost():
    def usd(model, provider="anthropic", **tokens):
        return cost(Usage(provider=provider, model=model, **tokens))

    million = 1_000_000
    assert usd("claude-sonnet-5-6", output_tokens=million) == 10
    assert usd("claude-sonnet-5-6", cached_tokens=million, cache_write_tokens=million) == pytest.approx(0.1 + 2.5)
    assert usd("claude-haiku-5-5", input_tokens=million) == 0.5  # long-prompt price
    assert usd("unknown", input_tokens=1) is None
    assert usd("grok-4.7", "xai", cached_tokens=1) is None
    assert usd("gpt-6.1-terra", "openai", input_tokens=300_000) is None


def test_usage_report_keeps_unknown_cost_apart(make):
    llm, _, _, db = make("openrouter", (200, openrouter('{"x": "ok"}')))
    assert usage_report(db)["totals"]["calls"] == 0
    ask(llm)
    report = usage_report(db)
    assert report["totals"]["cost_usd"] is None and report["totals"]["unknown_cost_calls"] == 1
    assert report["by_task"][0]["task"] == "t" and report["by_model"][0]["model"] == "vendor/m"
