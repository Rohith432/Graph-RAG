"""Conversations and remembered facts of one user at a time. Every statement filters by the principal's name."""

from __future__ import annotations

import builtins
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from ..config import Settings
from ..db import Database, now
from ..models import Answer, Conversation, Intent, Principal, Rewrite, Turn, UserFact
from ..retrieval.text import STOPWORDS, fts_query, tokens

EXPORT_VERSION = 1
DEFAULT_TITLE_CHARS = 60
MAX_TITLE_CHARS = 200
MAX_FACT_CHARS = 500

_CONVERSATION = """SELECT c.id, c.title, c.created_at, c.updated_at,
  (SELECT COUNT(*) FROM turns t WHERE t.conversation_id=c.id) turn_count FROM conversations c WHERE c.principal=?"""
_LIVE_FACT = "principal=? AND (expires_at IS NULL OR expires_at>?)"


def _storable(text: str) -> str:
    return text.encode("utf-8", "ignore").decode()  # SQLite refuses lone surrogates


def _short(question: str) -> str:
    text = " ".join(question.split())
    if len(text) <= DEFAULT_TITLE_CHARS:
        return text
    head = text[:DEFAULT_TITLE_CHARS]
    return (head.rsplit(" ", 1)[0] if " " in head else head) + "…"


def _added_phrases(standalone: str, own_words: set[str]) -> list[list[str]]:
    """Runs of words that the rewrite added and the user never typed: the names it carried over."""
    runs: list[list[str]] = [[]]
    for t in tokens(standalone):
        if t.norm in STOPWORDS or t.norm in own_words:
            runs.append([])
        else:
            runs[-1].append(t.norm.rstrip("+#"))
    return [r for r in runs if r]


def _rests_on(answer: Answer, document_ids: list[str]) -> list[str]:
    cited = [c.document_id for c in answer.citations]
    conflicting = [e.document_id for c in answer.conflicts for a in c.assertions for e in a.evidence]
    return list(dict.fromkeys([*document_ids, *cited, *conflicting]))


class SqliteConversationStore:
    def __init__(self, db: Database, settings: Settings):
        self.db, self.settings = db, settings

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """Overwrites what it removes. Needed for updates too: a longer title moves the row and would leave the old one behind."""
        with self.db.write() as con:
            con.execute("PRAGMA secure_delete=ON")
            yield con

    # ---------- conversations ----------
    def create(self, principal: Principal, title: str = "") -> Conversation:
        at = now()
        c = Conversation(id=uuid.uuid4().hex, title=_storable(title).strip()[:MAX_TITLE_CHARS], created_at=at, updated_at=at)
        with self._write() as con:
            con.execute("INSERT INTO conversations VALUES(?,?,?,?,?)", (c.id, principal.name, c.title, at, at))
        return c

    def list(self, principal: Principal) -> list[Conversation]:
        with self.db.connect() as con:
            return self._list(con, principal)

    def _list(self, con: sqlite3.Connection, principal: Principal) -> builtins.list[Conversation]:
        rows = con.execute(f"{_CONVERSATION} ORDER BY c.updated_at DESC, c.id", (principal.name,))
        return [Conversation(**dict(r)) for r in rows]

    def get(self, principal: Principal, conversation_id: str) -> Conversation | None:
        with self.db.connect() as con:
            row = con.execute(f"{_CONVERSATION} AND c.id=?", (principal.name, conversation_id)).fetchone()
        return Conversation(**dict(row)) if row else None

    def rename(self, principal: Principal, conversation_id: str, title: str) -> Conversation | None:
        """A blank title goes back to the first question. Does not extend retention."""
        title = _storable(title).strip()[:MAX_TITLE_CHARS]
        with self._write() as con:
            if not title:
                row = con.execute(
                    "SELECT t.question FROM turns t JOIN conversations c ON c.id=t.conversation_id"
                    " WHERE c.principal=? AND c.id=? ORDER BY t.ordinal LIMIT 1",
                    (principal.name, conversation_id),
                ).fetchone()
                title = _short(row["question"]) if row else ""
            con.execute("UPDATE conversations SET title=? WHERE principal=? AND id=?", (title, principal.name, conversation_id))
        return self.get(principal, conversation_id)

    def delete(self, principal: Principal, conversation_id: str) -> bool:
        return self._erase("DELETE FROM conversations WHERE principal=? AND id=?", (principal.name, conversation_id)) > 0

    def delete_all(self, principal: Principal) -> int:
        with self._write() as con:
            return sum(
                con.execute(f"DELETE FROM {table} WHERE principal=?", (principal.name,)).rowcount
                for table in ("conversations", "user_facts")
            )

    def _erase(self, sql: str, values: tuple[str, ...]) -> int:
        with self._write() as con:
            return con.execute(sql, values).rowcount

    # ---------- turns ----------
    def turns(self, principal: Principal, conversation_id: str, limit: int | None = None) -> builtins.list[Turn]:
        with self.db.connect() as con:
            con.execute("BEGIN")  # one snapshot: the permission check and the answer must belong together
            return self._turns(con, principal, conversation_id, limit)

    def _turns(
        self, con: sqlite3.Connection, principal: Principal, conversation_id: str, limit: int | None = None
    ) -> builtins.list[Turn]:
        rows = con.execute(
            """SELECT t.*, (SELECT json_group_array(document_id) FROM turn_documents WHERE turn_id=t.id) document_ids,
                 EXISTS(SELECT 1 FROM turn_documents x WHERE x.turn_id=t.id AND x.document_id NOT IN
                   (SELECT id FROM documents WHERE access_group IN (SELECT value FROM json_each(?)))) hidden
               FROM turns t JOIN conversations c ON c.id=t.conversation_id
               WHERE c.principal=? AND c.id=? ORDER BY t.ordinal DESC LIMIT ?""",
            (json.dumps(sorted(principal.groups)), principal.name, conversation_id, -1 if limit is None else max(0, limit)),
        ).fetchall()
        own = (
            self._own_words(con, principal.name, conversation_id)
            if any(r["standalone"] != r["question"] for r in rows)
            else set()
        )
        return [self._turn(con, row, principal, own) for row in reversed(rows)]

    def _turn(self, con: sqlite3.Connection, row: sqlite3.Row, principal: Principal, own: set[str]) -> Turn:
        withheld = row["withheld"] or ("no_access" if row["hidden"] else None)
        answer = Answer.model_validate_json(row["answer_json"]) if row["answer_json"] and not withheld else None
        standalone = row["standalone"]
        rewrite = Rewrite.model_validate_json(row["rewrite_json"]) if row["rewrite_json"] and not withheld else None
        # A name can also come from an earlier turn or from the graph, so the turn's own documents do not settle this.
        if standalone != row["question"] and (withheld or not self._findable(con, standalone, own, groups=principal.groups)):
            standalone, rewrite = row["question"], None
            if answer:
                answer.question = standalone
        return Turn(
            id=row["id"],
            conversation_id=row["conversation_id"],
            ordinal=row["ordinal"],
            question=row["question"],
            standalone=standalone,
            intent=Intent.model_validate_json(row["intent_json"]),
            rewrite=rewrite,
            focus=[] if withheld else json.loads(row["focus_json"]),
            document_ids=[] if withheld else json.loads(row["document_ids"]),
            answer=answer,
            withheld=withheld,
            created_at=row["created_at"],
        )

    @staticmethod
    def _own_words(con: sqlite3.Connection, name: str, conversation_id: str) -> set[str]:
        """What the user typed: questions of this conversation and remembered facts."""
        rows = con.execute(
            """SELECT t.question FROM turns t JOIN conversations c ON c.id=t.conversation_id WHERE c.principal=? AND c.id=?
               UNION ALL SELECT text FROM user_facts WHERE principal=?""",
            (name, conversation_id, name),
        )
        return {t.norm for r in rows for t in tokens(r[0])}

    @staticmethod
    def _findable(
        con: sqlite3.Connection, standalone: str, own: set[str], *, groups: frozenset[str] | None = None, gone: str = ""
    ) -> bool:
        """Is every added name still in some document of these groups (None: any group), other than the one being deleted?"""
        scope = "" if groups is None else " AND d.access_group IN (SELECT value FROM json_each(?))"
        values = () if groups is None else (json.dumps(sorted(groups)),)
        sql = f"""SELECT 1 FROM chunks_fts f JOIN chunks c ON c.id=f.chunk_id JOIN documents d ON d.id=c.document_id
                  WHERE chunks_fts MATCH ? AND d.id<>?{scope} LIMIT 1"""
        return all(
            con.execute(sql, (fts_query([" ".join(phrase)]), gone, *values)).fetchone()
            for phrase in _added_phrases(standalone, own)
        )

    def add_turn(
        self,
        principal: Principal,
        conversation_id: str,
        *,
        question: str,
        rewrite: Rewrite,
        intent: Intent,
        answer: Answer,
        document_ids: builtins.list[str],
        focus: builtins.list[str],
    ) -> Turn:
        """Raises LookupError when the conversation is not the caller's (or was deleted meanwhile)."""
        question, turn_id, at = _storable(question), uuid.uuid4().hex, now()
        documents = _rests_on(answer, document_ids)
        with self._write() as con:  # the write lock makes MAX(ordinal)+1 safe
            owner = (principal.name, conversation_id)
            if rewrite.clarify:  # its options are names from the earlier turns
                documents += [
                    r[0]
                    for r in con.execute(
                        """SELECT DISTINCT x.document_id FROM turn_documents x JOIN turns t ON t.id=x.turn_id
                           JOIN conversations c ON c.id=t.conversation_id WHERE c.principal=? AND c.id=?""",
                        owner,
                    )
                    if r[0] not in documents
                ]
            known = {
                r[0]
                for r in con.execute(
                    "SELECT id FROM documents WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(documents),)
                )
            }
            deleted = not known.issuperset(documents)  # while the question was being answered
            values = (
                turn_id,
                question,
                question if deleted else _storable(rewrite.standalone),
                intent.model_dump_json(),
                json.dumps([] if deleted else focus),
                None if deleted else _storable(answer.model_dump_json()),
                "deleted" if deleted else None,
                at,
                None if deleted else _storable(rewrite.model_dump_json()),
            )
            added = con.execute(
                """INSERT INTO turns(id, conversation_id, ordinal, question, standalone, intent_json, focus_json, answer_json,
                     withheld, created_at, rewrite_json)
                   SELECT ?1, c.id, 1+(SELECT COALESCE(MAX(ordinal), 0) FROM turns WHERE conversation_id=c.id), ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9
                   FROM conversations c WHERE c.principal=?10 AND c.id=?11""",
                (*values, *owner),
            ).rowcount
            if not added:
                raise LookupError("No such conversation")
            if not deleted:
                con.executemany("INSERT INTO turn_documents VALUES(?,?)", [(turn_id, d) for d in documents])
            con.execute(
                "UPDATE conversations SET updated_at=?, title=CASE title WHEN '' THEN ? ELSE title END WHERE principal=? AND id=?",
                (at, _short(question), *owner),
            )
            return self._turns(con, principal, conversation_id, 1)[0]

    # ---------- facts ----------
    def facts(self, principal: Principal) -> builtins.list[UserFact]:
        with self.db.connect() as con:
            return self._facts(con, principal)

    @staticmethod
    def _facts(con: sqlite3.Connection, principal: Principal) -> builtins.list[UserFact]:
        sql = f"SELECT id, text, created_at, expires_at FROM user_facts WHERE {_LIVE_FACT} ORDER BY created_at, rowid"
        return [UserFact(**dict(r)) for r in con.execute(sql, (principal.name, now()))]

    def add_fact(self, principal: Principal, text: str) -> UserFact:
        """`text` must be the user's own words. A fact already known is returned as it is. ValueError is safe to show."""
        text = _storable(text).strip()
        if not 1 <= len(text) <= MAX_FACT_CHARS:
            raise ValueError(f"A remembered fact needs 1 to {MAX_FACT_CHARS} characters.")
        key = " ".join(text.casefold().split())
        with self._write() as con:
            facts = self._facts(con, principal)
            for fact in facts:
                if " ".join(fact.text.casefold().split()) == key:
                    return fact
            if len(facts) >= self.settings.max_facts:
                raise ValueError(f"At most {self.settings.max_facts} facts can be remembered. Delete one first.")
            fact = UserFact(id=uuid.uuid4().hex, text=text, created_at=now())
            con.execute("INSERT INTO user_facts VALUES(?,?,?,?,NULL)", (fact.id, principal.name, text, fact.created_at))
        return fact

    def delete_fact(self, principal: Principal, fact_id: str) -> bool:
        return self._erase("DELETE FROM user_facts WHERE principal=? AND id=?", (principal.name, fact_id)) > 0

    # ---------- whole store ----------
    def export(self, principal: Principal) -> dict[str, Any]:
        """Applies the same access check as reading does."""
        with self.db.connect() as con:
            con.execute("BEGIN")
            conversations = [
                c.model_dump(mode="json") | {"turns": [t.model_dump(mode="json") for t in self._turns(con, principal, c.id)]}
                for c in self._list(con, principal)
            ]
            facts = [f.model_dump(mode="json") for f in self._facts(con, principal)]
        return {"schema_version": EXPORT_VERSION, "exported_at": now(), "conversations": conversations, "facts": facts}

    def forget_document(self, con: sqlite3.Connection, document_id: str) -> None:
        """Erase what rests on the document, for every user. The caller's transaction has secure_delete on."""
        con.execute(
            """UPDATE turns SET answer_json=NULL, withheld='deleted', standalone=question, rewrite_json=NULL, focus_json='[]'
               WHERE id IN (SELECT turn_id FROM turn_documents WHERE document_id=?)""",
            (document_id,),
        )
        con.execute(
            "DELETE FROM turn_documents WHERE turn_id IN (SELECT turn_id FROM turn_documents WHERE document_id=?)", (document_id,)
        )
        # Later turns may have carried a name over that only this document contained.
        own: dict[str, set[str]] = {}
        for row in con.execute(
            """SELECT t.id, t.conversation_id, t.question, t.standalone, t.answer_json, c.principal FROM turns t
               JOIN conversations c ON c.id=t.conversation_id WHERE t.standalone<>t.question"""
        ).fetchall():
            cid = row["conversation_id"]
            if cid not in own:
                own[cid] = self._own_words(con, row["principal"], cid)
            if not self._findable(con, row["standalone"], own[cid], gone=document_id):
                answer = json.loads(row["answer_json"]) | {"question": row["question"]} if row["answer_json"] else None
                con.execute(
                    "UPDATE turns SET standalone=question, rewrite_json=NULL, answer_json=? WHERE id=?",
                    (json.dumps(answer, ensure_ascii=False) if answer else None, row["id"]),
                )

    def expire(self) -> int:
        """Delete conversations unused for `conversation_days` and facts past their date, for every user."""
        days, removed = self.settings.conversation_days, 0
        with self._write() as con:
            if days > 0:
                limit = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="milliseconds")
                removed += con.execute("DELETE FROM conversations WHERE updated_at<?", (limit,)).rowcount
            removed += con.execute("DELETE FROM user_facts WHERE expires_at<=?", (now(),)).rowcount
        return removed
