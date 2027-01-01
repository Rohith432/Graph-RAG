"""Audit log and error descriptions. Both carry ids, counts and code locations only, never content."""

from __future__ import annotations

import traceback
from pathlib import Path

from ..db import Database, now


def audit(db: Database, principal: str, action: str, object_id: str | None = None, outcome: str = "ok", count: int | None = None):
    with db.write() as con:
        con.execute(
            "INSERT INTO audit_log(ts,principal,action,object_id,outcome,count) VALUES(?,?,?,?,?,?)",
            (now(), principal, action, object_id, outcome, count),
        )


def describe(exc: BaseException) -> str:
    """Exception type and call sites. The message is left out because it may quote document text or a key."""
    frames = traceback.extract_tb(exc.__traceback__)[-6:]
    where = " < ".join(f"{Path(f.filename).name}:{f.lineno}:{f.name}" for f in reversed(frames))
    return f"{type(exc).__name__} at {where or 'unknown'}"
