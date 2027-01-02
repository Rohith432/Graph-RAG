"""Content-addressed, exact-match cache: a SQLite file with a small in-memory LRU in front.

Values are JSON (zlib-compressed when large) or raw float32 bytes. Nothing is ever pickled.
See CACHING_STRATEGY.md for what each stage puts in its key.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
import weakref
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

# Bump a number to make every earlier entry of that stage unreachable (cleanup reclaims the space).
STAGE_VERSIONS: dict[str, int] = {
    "parse": 1,
    "entities": 1,
    "relations": 1,
    "embedding": 1,
    "graph_resolution": 1,
    "community_summary": 1,
    "retrieval": 1,
    "answer": 2,
}
LLM_STAGES = frozenset({"entities", "relations", "graph_resolution", "community_summary", "answer"})

_COMPRESS_OVER = 4096
_FLUSH_EVERY = 128  # pending hits/misses before last_used and counters are written
_FLUSH_SECONDS = 5.0
_SQL_BATCH = 500

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries(key TEXT PRIMARY KEY, stage TEXT NOT NULL, scope TEXT NOT NULL, value BLOB NOT NULL,
  size INTEGER NOT NULL, created REAL NOT NULL, last_used REAL NOT NULL, expires REAL, compute_ms REAL NOT NULL,
  hits INTEGER NOT NULL DEFAULT 0, llm INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS entries_lru ON entries(last_used);
CREATE TABLE IF NOT EXISTS deps(key TEXT NOT NULL, dep TEXT NOT NULL, PRIMARY KEY(dep, key)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS deps_key ON deps(key);
CREATE TABLE IF NOT EXISTS vectors(model TEXT NOT NULL, hash TEXT NOT NULL, dim INTEGER NOT NULL, value BLOB NOT NULL,
  size INTEGER NOT NULL, created REAL NOT NULL, last_used REAL NOT NULL, compute_ms REAL NOT NULL,
  hits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(model, hash));
CREATE INDEX IF NOT EXISTS vectors_lru ON vectors(last_used);
CREATE TABLE IF NOT EXISTS stats(stage TEXT PRIMARY KEY, hits INTEGER NOT NULL DEFAULT 0, misses INTEGER NOT NULL DEFAULT 0,
  saved_ms REAL NOT NULL DEFAULT 0, avoided_llm_calls INTEGER NOT NULL DEFAULT 0);
"""

_MISS = object()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class _Pending:
    """Hit bookkeeping held in memory so that a hit does not cost a write."""

    def __init__(self) -> None:
        self.touch: dict[tuple[str, ...], list[float]] = {}  # (key,) or (model, hash) -> [last_used, hits]
        self.stats: dict[str, list[float]] = {}  # stage -> [hits, misses, saved_ms, avoided_llm_calls]
        self.count = 0
        self.since = time.monotonic()


def _flush(con: sqlite3.Connection, lock: threading.RLock, pending: _Pending) -> None:
    with lock:
        if not pending.count:
            return
        try:
            con.execute("BEGIN IMMEDIATE")
            for ident, (used, hits) in pending.touch.items():
                table, where = ("entries", "key=?") if len(ident) == 1 else ("vectors", "model=? AND hash=?")
                con.execute(f"UPDATE {table} SET last_used=?, hits=hits+? WHERE {where}", (used, hits, *ident))
            con.executemany(
                "INSERT INTO stats VALUES(?,?,?,?,?) ON CONFLICT(stage) DO UPDATE SET hits=hits+excluded.hits,"
                " misses=misses+excluded.misses, saved_ms=saved_ms+excluded.saved_ms,"
                " avoided_llm_calls=avoided_llm_calls+excluded.avoided_llm_calls",
                [(stage, *values) for stage, values in pending.stats.items()],
            )
            con.execute("COMMIT")
        except sqlite3.Error:
            if con.in_transaction:
                con.execute("ROLLBACK")
            log.warning("cache statistics could not be written")
        pending.touch.clear()
        pending.stats.clear()
        pending.count = 0
        pending.since = time.monotonic()


class SqliteCache:
    """Implements interfaces.Cache. One connection, serialised by a lock; compute() runs outside that lock."""

    def __init__(self, path: Path, max_mb: float = 512, enabled: bool = True, *, mem_mb: float = 32, cleanup_every: int = 200):
        self.path = Path(path)
        self.max_bytes = int(max_mb * 1024 * 1024)
        self.enabled = enabled
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        os.chmod(self.path, 0o600)  # the -wal and -shm files inherit this mode
        self._con = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
        self._con.execute("PRAGMA auto_vacuum=INCREMENTAL")  # only takes effect before the first table exists
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA synchronous=NORMAL")
        self._con.execute("PRAGMA secure_delete=ON")  # removed document content must not linger in free pages
        self._con.executescript(_SCHEMA)
        self._lock = threading.RLock()
        self._pending = _Pending()
        self._finalizer = weakref.finalize(self, _flush, self._con, self._lock, self._pending)
        # key -> (payload, expires, compute_ms, llm, stage); payloads are immutable (str or bytes)
        self._mem: OrderedDict[Any, tuple[str | bytes, float | None, float, bool, str]] = OrderedDict()
        self._mem_bytes = 0
        self._mem_max = int(mem_mb * 1024 * 1024)
        self._data_version = self._read_data_version()
        self._flights: dict[str, list[Any]] = {}  # key -> [lock, users]
        self._epoch = 0  # advanced by invalidate/clear so that in-flight results are not stored afterwards
        self._cleanup_every = cleanup_every
        self._writes = 0
        self._bytes_written = 0

    # ---------- public ----------
    def get_or_compute(
        self,
        stage: str,
        key: dict[str, Any],
        compute: Callable[[], Any],
        *,
        scope: str = "",
        deps: Iterable[str] = (),
        ttl: float | None = None,
    ) -> tuple[Any, bool]:
        """Return (JSON value, hit). Concurrent callers with one key compute once; exceptions are not cached."""
        if not self.enabled:
            self._count(stage, miss=1)
            return json.loads(canonical_json(compute())), False
        digest = self._key(stage, key, scope)
        value = self._lookup(stage, digest)
        if value is not _MISS:
            return value, True
        with self._lock:
            flight = self._flights.setdefault(digest, [threading.RLock(), 0])
            flight[1] += 1
        try:
            with flight[0]:
                value = self._lookup(stage, digest)
                if value is not _MISS:
                    return value, True
                self._count(stage, miss=1)
                epoch = self._epoch
                started = time.perf_counter()
                result = compute()
                elapsed = (time.perf_counter() - started) * 1000
                text = canonical_json(result)
                try:
                    self._store(stage, digest, scope, text, result, deps, ttl, elapsed, epoch)
                except sqlite3.Error:
                    log.warning("cache write failed for stage %s", stage)
                return json.loads(text), False
        finally:
            with self._lock:
                flight[1] -= 1
                if not flight[1]:
                    del self._flights[digest]

    def get(self, stage: str, key: dict[str, Any], *, scope: str = "") -> Any | None:
        value = self._lookup(stage, self._key(stage, key, scope)) if self.enabled else _MISS
        if value is _MISS:
            self._count(stage, miss=1)
            return None
        return value

    def put(
        self,
        stage: str,
        key: dict[str, Any],
        value: Any,
        *,
        scope: str = "",
        deps: Iterable[str] = (),
        ttl: float | None = None,
    ) -> None:
        if self.enabled:
            self._store(stage, self._key(stage, key, scope), scope, canonical_json(value), value, deps, ttl, 0.0, self._epoch)

    def invalidate(self, dep: str) -> int:
        """Drop every entry, in any scope, that declared this dependency. "sha:<hash>" also drops that text's vectors."""
        with self._lock:
            self._epoch += 1
            if dep.startswith("sha:"):
                with self._transaction():
                    vectors = self._con.execute("DELETE FROM vectors WHERE hash=?", (dep[4:],)).rowcount
                if vectors:
                    self._drop_memory()
            keys = [row[0] for row in self._con.execute("SELECT key FROM deps WHERE dep=?", (dep,))]
            return self._delete_entries(keys)

    def clear(self, stage: str | None = None) -> int:
        with self._lock:
            self._epoch += 1
            _flush(self._con, self._lock, self._pending)
            where, args = ("", ()) if stage is None else (" WHERE stage=?", (stage,))
            with self._transaction():
                self._con.execute(f"DELETE FROM deps WHERE key IN (SELECT key FROM entries{where})", args)
                removed = self._con.execute(f"DELETE FROM entries{where}", args).rowcount
                if stage in (None, "embedding"):
                    removed += self._con.execute("DELETE FROM vectors").rowcount
            self._drop_memory()
            self._con.execute("PRAGMA incremental_vacuum").fetchall()
            return removed

    def cleanup(self) -> dict[str, int]:
        """Remove expired entries, then least recently used ones until at most 90% of max_bytes remains."""
        with self._lock:
            _flush(self._con, self._lock, self._pending)
            expired = [
                row[0]
                for row in self._con.execute("SELECT key FROM entries WHERE expires IS NOT NULL AND expires<=?", (time.time(),))
            ]
            self._delete_entries(expired)
            total = self._con.execute(
                "SELECT (SELECT COALESCE(SUM(size),0) FROM entries)+(SELECT COALESCE(SUM(size),0) FROM vectors)"
            ).fetchone()[0]
            excess = total - int(self.max_bytes * 0.9)
            keys: list[str] = []
            vectors: list[tuple[str, str]] = []
            if excess > 0:
                rows = self._con.execute(
                    "SELECT key, NULL, size, last_used FROM entries"
                    " UNION ALL SELECT model, hash, size, last_used FROM vectors ORDER BY 4"
                )
                for first, second, size, _ in rows:
                    if second is None:
                        keys.append(first)
                    else:
                        vectors.append((first, second))
                    excess -= size
                    if excess <= 0:
                        break
                rows.close()
                self._delete_entries(keys)
                with self._transaction():
                    self._con.executemany("DELETE FROM vectors WHERE model=? AND hash=?", vectors)
                for ident in vectors:
                    self._forget(ident)
            self._con.execute("PRAGMA incremental_vacuum").fetchall()
            self._writes = self._bytes_written = 0
            return {"expired": len(expired), "evicted": len(keys) + len(vectors)}

    def stats(self) -> dict[str, Any]:
        """{stage: {entries, bytes, hits, misses, hit_rate, saved_ms, avoided_llm_calls}}, persisted across restarts."""
        with self._lock:
            _flush(self._con, self._lock, self._pending)
            out: dict[str, dict[str, Any]] = {}

            def stage(name: str) -> dict[str, Any]:
                zero = {"entries": 0, "bytes": 0, "hits": 0, "misses": 0, "hit_rate": 0.0, "saved_ms": 0.0}
                return out.setdefault(name, {**zero, "avoided_llm_calls": 0})

            for name, hits, misses, saved, avoided in self._con.execute("SELECT * FROM stats"):
                stage(name).update(hits=hits, misses=misses, saved_ms=round(saved, 3), avoided_llm_calls=avoided)
                stage(name)["hit_rate"] = hits / (hits + misses) if hits + misses else 0.0
            for name, count, size in self._con.execute("SELECT stage, COUNT(*), SUM(size) FROM entries GROUP BY stage"):
                stage(name).update(entries=count, bytes=size)
            count, size = self._con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM vectors").fetchone()
            if count:
                current = stage("embedding")
                current["entries"] += count
                current["bytes"] += size
            return out

    def entries(self, stage: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """Metadata of the most recently used entries. Never values."""
        with self._lock:
            _flush(self._con, self._lock, self._pending)
            where, args = ("", ()) if stage is None else (" WHERE stage=?", (stage,))
            sql = f"SELECT key, stage, scope, size, created, last_used, expires, compute_ms, hits FROM entries{where}"
            if stage in (None, "embedding"):
                sql += (
                    " UNION ALL SELECT model||':'||hash, 'embedding', '', size, created, last_used, NULL, compute_ms, hits"
                    " FROM vectors"
                )
            cursor = self._con.execute(f"{sql} ORDER BY last_used DESC LIMIT ?", (*args, max(0, limit)))
            names = [column[0] for column in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor]

    def get_many_vectors(self, model: str, hashes: Iterable[str]) -> dict[str, np.ndarray]:
        """Cached float32 vectors (read-only arrays) for the hashes that are present."""
        wanted = list(dict.fromkeys(hashes))
        if not self.enabled:
            self._count("embedding", miss=len(wanted))
            return {}
        column = self._model_column(model)
        found: dict[str, np.ndarray] = {}
        with self._lock:
            self._check_external_writes()
            absent = []
            for digest in wanted:
                item = self._mem.get((column, digest))
                if item is None:
                    absent.append(digest)
                else:
                    self._mem.move_to_end((column, digest))
                    found[digest] = np.frombuffer(item[0], dtype=np.float32)
                    self._record_hit("embedding", (column, digest), item[2], False)
            for start in range(0, len(absent), _SQL_BATCH):
                batch = absent[start : start + _SQL_BATCH]
                marks = ",".join("?" * len(batch))
                rows = self._con.execute(
                    f"SELECT hash, dim, value, compute_ms FROM vectors WHERE model=? AND hash IN ({marks})", (column, *batch)
                ).fetchall()
                for digest, dim, blob, ms in rows:
                    if (
                        not isinstance(blob, bytes)
                        or len(blob) != dim * 4
                        or not np.isfinite(np.frombuffer(blob, np.float32)).all()
                    ):
                        self._con.execute("DELETE FROM vectors WHERE model=? AND hash=?", (column, digest))
                        continue
                    found[digest] = np.frombuffer(blob, dtype=np.float32)
                    self._remember((column, digest), (blob, None, ms, False, "embedding"))
                    self._record_hit("embedding", (column, digest), ms, False)
            self._count("embedding", miss=len(wanted) - len(found))
        return found

    def put_vectors(self, model: str, mapping: Mapping[str, np.ndarray], *, compute_ms: float = 0.0) -> None:
        """Store vectors by text hash. compute_ms is the cost of one vector, used for saved_ms."""
        if not self.enabled or not mapping:
            return
        column = self._model_column(model)
        now = time.time()
        rows = []
        for digest, vector in mapping.items():
            blob = np.ascontiguousarray(vector, dtype=np.float32).tobytes()
            rows.append((column, digest, len(blob) // 4, blob, len(blob), now, now, compute_ms))
        with self._lock:
            with self._transaction():
                self._con.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?,?,?,?,?,?,?,0)", rows)
            for row in rows:
                self._remember((column, row[1]), (row[3], None, compute_ms, False, "embedding"))
            self._after_write(len(rows), sum(row[4] for row in rows))

    def close(self) -> None:
        with self._lock:
            self._finalizer()
            self._con.close()

    # ---------- internals ----------
    @staticmethod
    def _key(stage: str, key: dict[str, Any], scope: str) -> str:
        material = canonical_json([stage, STAGE_VERSIONS.get(stage, 1), scope, key])
        return hashlib.sha256(material.encode()).hexdigest()

    @staticmethod
    def _model_column(model: str) -> str:
        return f"{STAGE_VERSIONS['embedding']}:{model}"

    def _lookup(self, stage: str, digest: str) -> Any:
        """Parsed value (a fresh object every time) or _MISS. Counts hits only."""
        with self._lock:
            self._check_external_writes()
            item = self._mem.get(digest)
            from_disk = item is None
            if from_disk:
                row = self._con.execute("SELECT value, expires, compute_ms, llm FROM entries WHERE key=?", (digest,)).fetchone()
                if row is None:
                    return _MISS
                payload, expires, ms, llm = row
            else:
                payload, expires, ms, llm, _ = item
            if expires is not None and expires <= time.time():
                self._delete_entries([digest])
                return _MISS
            try:
                if isinstance(payload, bytes):
                    payload = zlib.decompress(payload).decode()
                value = json.loads(payload)
            except (zlib.error, ValueError, TypeError):
                log.warning("corrupt cache entry removed (stage %s)", stage)
                self._delete_entries([digest])
                return _MISS
            if from_disk:
                self._remember(digest, (payload, expires, ms, bool(llm), stage))
            else:
                self._mem.move_to_end(digest)
            self._record_hit(stage, (digest,), ms, bool(llm))
            return value

    def _store(
        self,
        stage: str,
        digest: str,
        scope: str,
        text: str,
        value: Any,
        deps: Iterable[str],
        ttl: float | None,
        compute_ms: float,
        epoch: int,
    ) -> None:
        raw = text.encode()
        payload: str | bytes = zlib.compress(raw, 1) if len(raw) > _COMPRESS_OVER else text
        size = len(payload) if isinstance(payload, bytes) else len(raw)
        now = time.time()
        expires = None if ttl is None else now + ttl
        llm = isinstance(value, dict) and value.get("_llm") is True
        dependencies = [(digest, dep) for dep in set(deps)]
        with self._lock:
            if epoch != self._epoch or size > self.max_bytes * 0.9:
                return
            with self._transaction():
                self._con.execute(
                    "INSERT OR REPLACE INTO entries VALUES(?,?,?,?,?,?,?,?,?,0,?)",
                    (digest, stage, scope, payload, size, now, now, expires, compute_ms, llm),
                )
                self._con.execute("DELETE FROM deps WHERE key=?", (digest,))
                self._con.executemany("INSERT INTO deps VALUES(?,?)", dependencies)
            self._remember(digest, (text, expires, compute_ms, llm, stage))
            _flush(self._con, self._lock, self._pending)
            self._after_write(1, size)

    def _after_write(self, writes: int, size: int) -> None:
        self._writes += writes
        self._bytes_written += size
        if self._writes >= self._cleanup_every or self._bytes_written > self.max_bytes * 0.1:
            self.cleanup()

    def _transaction(self) -> _Transaction:
        return _Transaction(self._con)

    def _delete_entries(self, keys: list[str]) -> int:
        if not keys:
            return 0
        params = [(key,) for key in keys]
        with self._transaction():
            self._con.executemany("DELETE FROM deps WHERE key=?", params)
            removed = self._con.executemany("DELETE FROM entries WHERE key=?", params).rowcount
        for key in keys:
            self._forget(key)
        return removed

    def _remember(self, ident: Any, item: tuple[str | bytes, float | None, float, bool, str]) -> None:
        self._forget(ident)
        if len(item[0]) > self._mem_max:
            return
        self._mem[ident] = item
        self._mem_bytes += len(item[0])  # characters for JSON text: an estimate, not exact heap use
        while self._mem_bytes > self._mem_max:
            self._mem_bytes -= len(self._mem.popitem(last=False)[1][0])

    def _forget(self, ident: Any) -> None:
        item = self._mem.pop(ident, None)
        if item is not None:
            self._mem_bytes -= len(item[0])

    def _drop_memory(self) -> None:
        self._mem.clear()
        self._mem_bytes = 0

    def _read_data_version(self) -> int:
        return self._con.execute("PRAGMA data_version").fetchone()[0]

    def _check_external_writes(self) -> None:
        """Another process (or instance) wrote to the file, so memory may hold invalidated entries."""
        version = self._read_data_version()
        if version != self._data_version:
            self._data_version = version
            self._drop_memory()

    def _record_hit(self, stage: str, ident: tuple[str, ...], ms: float, llm: bool) -> None:
        touch = self._pending.touch.setdefault(ident, [0.0, 0])
        touch[0] = time.time()
        touch[1] += 1
        self._count(stage, hit=1, saved_ms=ms, avoided=int(llm and stage in LLM_STAGES))

    def _count(self, stage: str, hit: int = 0, miss: int = 0, saved_ms: float = 0.0, avoided: int = 0) -> None:
        with self._lock:
            values = self._pending.stats.setdefault(stage, [0, 0, 0.0, 0])
            for index, amount in enumerate((hit, miss, saved_ms, avoided)):
                values[index] += amount
            self._pending.count += 1
            if self._pending.count >= _FLUSH_EVERY or time.monotonic() - self._pending.since >= _FLUSH_SECONDS:
                _flush(self._con, self._lock, self._pending)


class _Transaction:
    def __init__(self, con: sqlite3.Connection):
        self.con = con

    def __enter__(self) -> None:
        self.con.execute("BEGIN IMMEDIATE")

    def __exit__(self, exc_type: object, *_: object) -> None:
        self.con.execute("ROLLBACK" if exc_type else "COMMIT")
