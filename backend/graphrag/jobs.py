"""Background work: a jobs table and one worker thread. Queued jobs survive a restart."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Callable
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .db import Database, now
from .interfaces import IngestError
from .llm import LLMError
from .security.audit import describe

log = logging.getLogger(__name__)

Status = Literal["queued", "running", "done", "failed", "skipped"]
Progress = Callable[[str, float], None]
MAX_ATTEMPTS = 3


class Job(BaseModel):
    id: str
    kind: Literal["ingest", "reindex", "delete"]
    document_id: str | None = None
    filename: str | None = None
    status: Status
    stage: str | None = None
    progress: float = 0.0
    error: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str
    principal: str = Field(exclude=True)
    access_group: str = Field(exclude=True)


class Interrupted(Exception):
    """The program is shutting down; the job goes back to the queue."""


def _job(row: sqlite3.Row) -> Job:
    data = dict(row)
    return Job(detail=json.loads(data.pop("detail_json")), **data)


class JobStore:
    def __init__(self, db: Database):
        self.db = db

    def create(self, kind: str, principal: str, access_group: str, **fields: Any) -> Job:
        stamp = now()
        job = Job(
            **{"id": uuid4().hex, "status": "queued", **fields},
            kind=kind, principal=principal, access_group=access_group, created_at=stamp, updated_at=stamp,
        )  # fmt: skip
        values = {**job.model_dump(exclude={"detail"}), "principal": principal, "access_group": access_group}
        values["detail_json"] = json.dumps(job.detail)
        with self.db.write() as con:
            con.execute(f"INSERT INTO jobs({','.join(values)}) VALUES({','.join('?' * len(values))})", list(values.values()))
        return job

    def get(self, job_id: str) -> Job | None:
        with self.db.connect() as con:
            row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return _job(row) if row else None

    def list(self, groups: frozenset[str], active: bool = False, limit: int = 200) -> list[Job]:
        where = " AND status IN ('queued','running')" if active else ""
        with self.db.connect() as con:
            rows = con.execute(
                f"SELECT * FROM jobs WHERE access_group IN (SELECT value FROM json_each(?)){where} ORDER BY rowid DESC LIMIT ?",
                (json.dumps(sorted(groups)), limit),
            ).fetchall()
        return [_job(row) for row in rows]

    def update(self, job_id: str, **fields: Any) -> None:
        if "detail" in fields:
            fields["detail_json"] = json.dumps(fields.pop("detail"))
        fields["updated_at"] = now()
        with self.db.write() as con:
            con.execute(f"UPDATE jobs SET {','.join(f'{name}=?' for name in fields)} WHERE id=?", (*fields.values(), job_id))

    def claim(self) -> Job | None:
        """Oldest queued job, now marked running."""
        with self.db.write() as con:
            row = con.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
            if row is None:
                return None
            con.execute("UPDATE jobs SET status='running', updated_at=? WHERE id=?", (now(), row["id"]))
        return _job(row).model_copy(update={"status": "running"})

    def requeue_running(self) -> None:
        """After a crash. A job that was running in several crashes is the likely cause, so it is given up."""
        with self.db.connect() as con:
            jobs = [_job(row) for row in con.execute("SELECT * FROM jobs WHERE status='running'")]
        for job in jobs:
            attempts = job.detail.get("attempts", 1) + 1
            if attempts > MAX_ATTEMPTS:
                self.update(job.id, status="failed", error="The program stopped several times while processing this file")
            else:
                self.update(job.id, status="queued", stage=None, progress=0.0, detail={"attempts": attempts})


class JobRunner:
    """`handler(job, progress)` does the work and returns (status, document_id, detail). `idle` runs when the queue is empty."""

    def __init__(
        self,
        store: JobStore,
        handler: Callable[[Job, Progress], tuple[Status, str | None, dict[str, Any]]],
        idle: Callable[[], None] = lambda: None,
    ):
        self.store = store
        self.handler = handler
        self.idle = idle
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def submit(self, kind: str, principal: str, access_group: str, **fields: Any) -> Job:
        job = self.store.create(kind, principal, access_group, **fields)
        self._wake.set()
        return job

    def enqueue(self, job: Job) -> Job:
        """Hand over a job whose file has been received."""
        self.store.update(job.id, status="queued", stage=None)
        self._wake.set()
        return self.store.get(job.id) or job

    def run(self, job: Job) -> Job:
        """Execute one job in the calling thread and record the outcome."""
        shown = (None, -1.0)

        def progress(stage: str, fraction: float) -> None:
            nonlocal shown
            if self._stop.is_set():
                raise Interrupted
            if stage != shown[0] or fraction - shown[1] >= 0.02:
                shown = (stage, fraction)
                self.store.update(job.id, stage=stage, progress=round(fraction, 3))

        try:
            status, document_id, detail = self.handler(job, progress)
            self.store.update(job.id, status=status, document_id=document_id, detail=detail, stage=None, progress=1.0)
        except Interrupted:
            self.store.update(job.id, status="queued", stage=None, progress=0.0)
        except (IngestError, LLMError) as exc:  # both are written to be shown
            self.store.update(job.id, status="failed", error=str(exc))
        except Exception as exc:
            log.error("job %s failed: %s", job.id, describe(exc))
            self.store.update(job.id, status="failed", error="Internal error; the previous state was kept")
        return self.store.get(job.id) or job

    def start(self) -> None:
        self.store.requeue_running()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="graphrag-jobs", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 30.0) -> None:
        """Interrupt at the next safe point. A job that does not get there in time is requeued at the next start."""
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            job = None
            try:
                job = self.store.claim()
                if job is None:
                    self.idle()
            except Exception as exc:
                log.error("job queue or idle work failed: %s", describe(exc))
            if job:
                self.run(job)
            else:
                self._wake.wait(5.0)
