"""Prices, the usage ledger and the GET /usage report."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from ..db import Database, now
from ..models import Usage

CATALOG: dict[str, Any] = json.loads(Path(__file__).with_name("models.json").read_text())

_collector: ContextVar[list[Usage] | None] = ContextVar("graphrag_usage", default=None)


@contextmanager
def collect_usage() -> Iterator[list[Usage]]:
    """Collect the usage of every call made by this thread/task inside the block (for QueryResponse.usage)."""
    used: list[Usage] = []
    token = _collector.set(used)
    try:
        yield used
    finally:
        _collector.reset(token)


def cost(usage: Usage) -> float | None:
    """USD, or None when any price that applies is unknown."""
    price = CATALOG["models"].get(usage.provider, {}).get(usage.model)
    if price is None:
        return None
    rate_in, rate_out = price["input"], price["output"]
    long = price.get("long_context")
    if long and usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens > long["above"]:
        rate_in, rate_out = long["input"], long["output"]
    if rate_in is None or rate_out is None:
        return None
    total = usage.input_tokens * rate_in + usage.output_tokens * rate_out
    for tokens, multiplier in ((usage.cached_tokens, price["cache_read"]), (usage.cache_write_tokens, price["cache_write"])):
        if tokens and multiplier is None:
            return None
        total += tokens * rate_in * (multiplier or 0)
    return total / 1e6


def record(db: Database, task: str, usage: Usage, retries: int) -> None:
    """Own write transaction: never call an LLM while holding Database.write(), it would wait for itself."""
    with db.write() as con:
        con.execute(
            "INSERT INTO usage_ledger(ts,task,provider,model,input_tokens,cached_tokens,cache_write_tokens,output_tokens,"
            "cost_usd,retries) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                now(), task, usage.provider, usage.model, usage.input_tokens, usage.cached_tokens,
                usage.cache_write_tokens, usage.output_tokens, usage.cost_usd, retries,
            ),
        )  # fmt: skip
    used = _collector.get()
    if used is not None:
        used.append(usage)


def add(a: Usage, b: Usage) -> Usage:
    known = a.cost_usd is not None and b.cost_usd is not None
    return Usage(
        provider=b.provider,
        model=b.model,
        input_tokens=a.input_tokens + b.input_tokens,
        cached_tokens=a.cached_tokens + b.cached_tokens,
        cache_write_tokens=a.cache_write_tokens + b.cache_write_tokens,
        output_tokens=a.output_tokens + b.output_tokens,
        cost_usd=a.cost_usd + b.cost_usd if known else None,
    )


_SUMS = (
    "COUNT(*) AS calls, COALESCE(SUM(input_tokens),0) AS input_tokens, COALESCE(SUM(cached_tokens),0) AS cached_tokens, "
    "COALESCE(SUM(cache_write_tokens),0) AS cache_write_tokens, COALESCE(SUM(output_tokens),0) AS output_tokens, "
    "COALESCE(SUM(retries),0) AS retries, SUM(cost_usd) AS cost_usd, COUNT(*)-COUNT(cost_usd) AS unknown_cost_calls"
)


def usage_report(db: Database, recent: int = 50) -> dict[str, Any]:
    """Shape of GET /usage. cost_usd sums the calls with a known price and is None when none has one;
    unknown_cost_calls says how many calls that sum leaves out."""
    with db.connect() as con:

        def rows(sql: str, *args: Any) -> list[dict[str, Any]]:
            return [dict(r) for r in con.execute(sql, args)]

        return {
            "totals": rows(f"SELECT {_SUMS} FROM usage_ledger")[0],
            "by_task": rows(f"SELECT task, {_SUMS} FROM usage_ledger GROUP BY task ORDER BY calls DESC, task"),
            "by_model": rows(
                f"SELECT provider, model, {_SUMS} FROM usage_ledger GROUP BY provider, model ORDER BY calls DESC, model"
            ),
            "recent": rows(
                "SELECT ts, task, provider, model, input_tokens, cached_tokens, cache_write_tokens, output_tokens, cost_usd,"
                " retries FROM usage_ledger ORDER BY id DESC LIMIT ?",
                recent,
            ),
        }
