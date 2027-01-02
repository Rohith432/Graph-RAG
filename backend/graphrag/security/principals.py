"""Users of this installation. Only the SHA-256 of a token is stored."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path

from ..db import Database
from ..models import Principal

LOCAL_ADMIN = "local-admin"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


def _sha256(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def _checked_groups(groups: list[str]) -> str:
    unique = sorted(set(groups))
    if not unique or not all(_NAME.fullmatch(group) for group in unique):
        raise ValueError("Give at least one group; use letters, digits, '.', '_' and '-' only")
    return json.dumps(unique)


def _principal(row) -> Principal:
    return Principal(name=row["name"], groups=frozenset(json.loads(row["groups_json"])), is_admin=bool(row["is_admin"]))


def _drop_memory(con: sqlite3.Connection, name: str) -> None:
    con.execute("PRAGMA secure_delete=ON")
    for table in ("conversations", "user_facts"):
        con.execute(f"DELETE FROM {table} WHERE principal=?", (name,))


class Principals:
    def __init__(self, db: Database):
        self.db = db

    def authenticate(self, token: str) -> Principal | None:
        presented, found = _sha256(token), None
        with self.db.connect() as con:
            for row in con.execute("SELECT * FROM principals").fetchall():  # every row is compared: no early exit
                if hmac.compare_digest(presented, row["token_sha256"]):
                    found = row
        return _principal(found) if found else None

    def get(self, name: str) -> Principal | None:
        with self.db.connect() as con:
            row = con.execute("SELECT * FROM principals WHERE name=?", (name,)).fetchone()
        return _principal(row) if row else None

    def list(self) -> list[Principal]:
        with self.db.connect() as con:
            return [_principal(row) for row in con.execute("SELECT * FROM principals ORDER BY name")]

    def add(self, name: str, groups: list[str], is_admin: bool = False) -> str | None:
        """Create a user and return the token, which cannot be shown again. An existing user only gets the new groups."""
        if not _NAME.fullmatch(name):
            raise ValueError("User names use letters, digits, '.', '_' and '-' only")
        groups_json = _checked_groups(groups)
        token = secrets.token_urlsafe(32)
        with self.db.write() as con:
            if con.execute("SELECT 1 FROM principals WHERE name=?", (name,)).fetchone():
                admin = is_admin or name == LOCAL_ADMIN
                con.execute("UPDATE principals SET groups_json=?, is_admin=? WHERE name=?", (groups_json, admin, name))
                return None
            _drop_memory(con, name)  # left by an older version or a restored backup
            con.execute("INSERT INTO principals VALUES(?,?,?,?)", (name, _sha256(token), groups_json, is_admin))
        return token

    def rotate(self, name: str, data_dir: Path) -> str | None:
        """Replace a user's token: the old one stops working at once. None when there is no such user."""
        if name == LOCAL_ADMIN:  # its file is the source of truth
            (data_dir / "admin.token").unlink(missing_ok=True)
            return self.ensure_local_admin(data_dir)
        token = secrets.token_urlsafe(32)
        with self.db.write() as con:
            changed = con.execute("UPDATE principals SET token_sha256=? WHERE name=?", (_sha256(token), name)).rowcount
        return token if changed else None

    def remove(self, name: str) -> bool:
        """Also deletes their conversations and facts: somebody else may get the name later."""
        if name == LOCAL_ADMIN:
            raise ValueError("The local admin cannot be removed")
        with self.db.write() as con:
            _drop_memory(con, name)
            return con.execute("DELETE FROM principals WHERE name=?", (name,)).rowcount > 0

    def ensure_local_admin(self, data_dir: Path) -> str:
        """Token of the local admin. The 0600 file is the source of truth, so it survives a restored database."""
        path = data_dir / "admin.token"
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
                file.write(secrets.token_urlsafe(32))
        except FileExistsError:
            os.chmod(path, 0o600)
        token = path.read_text().strip()
        if len(token) < 32:
            raise ValueError("admin.token is damaged; delete the file and start again")
        with self.db.write() as con:
            con.execute(
                "INSERT INTO principals VALUES(?,?,?,1) ON CONFLICT(name) DO UPDATE SET token_sha256=excluded.token_sha256, is_admin=1",
                (LOCAL_ADMIN, _sha256(token), '["default"]'),
            )
        return token
