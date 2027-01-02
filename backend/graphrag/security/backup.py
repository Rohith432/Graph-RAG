"""Backup and restore of the database and the original files in one private tar file."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path

from ..config import Settings
from ..db import Database

_MEMBER = re.compile(r"graphrag\.db|files/[0-9a-f]{32}")


def _hash(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _snapshot(db: Database, target: Path) -> list[str]:
    """Consistent copy through the SQLite backup API. Returns the stored files it refers to."""
    target.unlink(missing_ok=True)
    with db.connect() as source, closing(sqlite3.connect(target, isolation_level=None)) as copy:
        source.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")  # one self-contained file
        copy.execute("DELETE FROM jobs WHERE status IN ('queued','running')")  # their uploads are not in the backup
        return [row[0] for row in copy.execute("SELECT stored_path FROM documents ORDER BY id")]


def backup(settings: Settings, db: Database, target: Path) -> int:
    """Write `target` (which must not exist) with mode 0600. Returns the number of documents in it."""
    if target.exists():
        raise ValueError("The backup file already exists")
    files = settings.data_dir / "files"
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as work:
        copies = Path(work) / "files"
        for attempt in range(3):  # a file can be replaced or deleted after the snapshot; then take a newer one
            names = _snapshot(db, Path(work) / "graphrag.db")
            shutil.rmtree(copies, ignore_errors=True)
            copies.mkdir()
            try:
                for name in names:
                    shutil.copyfile(files / name, copies / name)
                break
            except FileNotFoundError:
                if attempt == 2:
                    raise ValueError("A stored file is missing; run 'validate' to find out which document") from None
        members = {"graphrag.db": Path(work) / "graphrag.db", **{f"files/{name}": copies / name for name in names}}
        manifest = Path(work) / "manifest.json"
        manifest.write_text(json.dumps({name: _hash(path) for name, path in members.items()}))
        part = target.with_name(target.name + ".part")
        try:
            descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as raw, tarfile.open(fileobj=raw, mode="w") as tar:
                for name, path in {"manifest.json": manifest, **members}.items():
                    tar.add(path, name, recursive=False)
            part.rename(target)
        finally:
            part.unlink(missing_ok=True)
    return len(names)


def _extract(source: Path, work: Path) -> None:
    """Only known names, only regular files, every hash checked. Nothing in the archive decides where data is written."""
    (work / "files").mkdir()
    with tarfile.open(source, "r:") as tar:
        first = tar.next()
        if first is None or first.name != "manifest.json" or not first.isreg() or first.size > 50_000_000:
            raise ValueError("This is not a GraphRAG backup")
        manifest = json.load(tar.extractfile(first))
        if not isinstance(manifest, dict) or "graphrag.db" not in manifest or not all(map(_MEMBER.fullmatch, manifest)):
            raise ValueError("This is not a GraphRAG backup")
        missing = dict(manifest)
        for member in iter(tar.next, None):
            if not member.isreg() or member.name not in missing:
                raise ValueError("The backup contains an unexpected entry")
            path = work / member.name
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as target:
                shutil.copyfileobj(tar.extractfile(member), target)
            if _hash(path) != missing.pop(member.name):
                raise ValueError("The backup is damaged")
    if missing:
        raise ValueError("The backup is incomplete")


def restore(settings: Settings, source: Path, replace: bool = False) -> int:
    """Put a backup in place. Call only while nothing else uses the data directory. Returns the number of documents."""
    data = settings.data_dir
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    if settings.db_path.exists() and not replace:
        raise ValueError("The data directory is not empty; use --replace to overwrite it")
    with tempfile.TemporaryDirectory(dir=data) as name:
        work = Path(name)
        try:
            _extract(source, work)
            with closing(sqlite3.connect(work / "graphrag.db")) as con:
                sound = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                referenced = {f"{row[0]}" for row in con.execute("SELECT stored_path FROM documents")}
        except (tarfile.TarError, sqlite3.DatabaseError, UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("The backup is damaged") from None
        if not sound or not referenced <= {path.name for path in (work / "files").iterdir()}:
            raise ValueError("The backup is damaged")
        # The cache goes too: index versions of the restored database can repeat ones already used as keys.
        for path in (settings.db_path, settings.cache_path):
            for suffix in ("", "-wal", "-shm"):
                path.with_name(path.name + suffix).unlink(missing_ok=True)
        shutil.rmtree(data / "files", ignore_errors=True)
        (work / "files").rename(data / "files")
        os.chmod(data / "files", 0o700)
        (work / "graphrag.db").rename(settings.db_path)
    return len(referenced)
