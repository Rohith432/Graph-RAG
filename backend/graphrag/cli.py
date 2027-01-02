"""Command line: python -m graphrag.cli --help"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import get_args

from .cache.store import SqliteCache
from .config import Settings
from .conversation.service import UnknownConversation
from .db import Database
from .llm import LLMError
from .models import Mode
from .pipeline import empty_logs
from .security.audit import audit
from .security.backup import backup, restore
from .security.principals import LOCAL_ADMIN, Principals

DEV_PORT = 5173  # frontend/vite.config.ts


@contextmanager
def exclusive(data_dir: Path) -> Iterator[None]:
    """One program at a time may run jobs on a data directory. The lock goes away with the process."""
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(data_dir / "worker.lock", "a+") as file:
        try:
            if sys.platform == "win32":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("The server or another command is using this data directory; stop it first") from None
        yield


def _services(settings: Settings):
    from .app import build

    return build(settings)


def serve(args, settings: Settings) -> int:
    import uvicorn

    from .api import create_app

    if args.container:
        if not any(Path(marker).exists() for marker in ("/.dockerenv", "/run/.containerenv")):
            raise ValueError("--container is only for use inside a container")
        host = "0.0.0.0"  # noqa: S104 - reachable only through the port that Docker publishes on the host's loopback
    elif settings.host in ("127.0.0.1", "localhost"):
        host = "127.0.0.1"
    else:
        raise ValueError("GRAPHRAG_HOST must be 127.0.0.1: this program is for local use only")
    with exclusive(settings.data_dir):
        services = _services(settings)
        token = Principals(services.db).ensure_local_admin(settings.data_dir)
        app = create_app(services, extra_ports=[DEV_PORT] if args.dev else [])
        port = DEV_PORT if args.dev else settings.port
        print(f"Open http://127.0.0.1:{port}/#token={token}", flush=True)
        # No access log: request paths can contain search text.
        uvicorn.run(app, host=host, port=settings.port, access_log=False, log_level="warning", server_header=False)
    return 0


def ingest(args, settings: Settings) -> int:
    paths = [p for path in args.paths for p in (sorted(path.rglob("*")) if path.is_dir() else [path])]
    files = [p for p in paths if not p.is_dir() and not p.name.startswith(".")]
    failed = 0
    with exclusive(settings.data_dir):
        services = _services(settings)
        for path in files:
            try:
                job = services.pipeline.ingest_path(path, access_group=args.group, more_to_come=True)
            except OSError:
                print(f"{path}: cannot be read")
                failed += 1
                continue
            failed += job.status == "failed"
            print(f"{path}: {job.error or job.status}", flush=True)
        services.pipeline.settle_graph()
        audit(services.db, LOCAL_ADMIN, "document.upload", count=len(files) - failed)
    return 1 if failed else 0


def _local_admin(services, settings: Settings):
    principals = Principals(services.db)
    principals.ensure_local_admin(settings.data_dir)
    return principals.get(LOCAL_ADMIN)


def _ask(services, who, question: str, conversation_id: str | None, mode: str) -> None:
    try:
        response = services.chat.ask(question, who, conversation_id, mode)
    except UnknownConversation:
        raise ValueError("No such conversation") from None
    audit(services.db, LOCAL_ADMIN, "query", count=len(response.answer.citations))
    if response.turn and response.turn.rewrite.changed:
        print(f"(searched: {response.turn.rewrite.standalone})")
    elif response.understanding and response.understanding.question != question:
        print(f"(searched: {response.understanding.question})")
    print(response.answer.text)
    for c in response.answer.citations:
        print(f'  [{c.n}] {c.document_title}{f", p. {c.page}" if c.page else ""}: "{c.quote}"')


def ask(args, settings: Settings) -> int:
    services = _services(settings)
    _ask(services, _local_admin(services, settings), args.question, args.conversation, args.mode)
    return 0


def chat(args, settings: Settings) -> int:
    """One conversation, until an empty line or the end of the input."""
    services = _services(settings)
    who = _local_admin(services, settings)
    conversation_id = args.conversation or services.conversations.create(who).id
    print(f"Conversation {conversation_id}. An empty line ends it.")
    while True:
        try:
            question = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not question:
            return 0
        try:
            _ask(services, who, question[:2000], conversation_id, args.mode)
        except LLMError as exc:  # the next message may work again
            print(f"Error: {exc}", file=sys.stderr)


def user(args, settings: Settings) -> int:
    db = Database(settings.db_path)
    principals = Principals(db)
    principals.ensure_local_admin(settings.data_dir)
    if args.action == "list":
        for p in principals.list():
            print(f"{p.name}\t{','.join(sorted(p.groups))}{'	admin' if p.is_admin else ''}")
        return 0
    if args.action == "remove":
        if not principals.remove(args.name):
            raise ValueError("No such user")
        # Their questions are in the saved answers too; a running server notices the change.
        cache = SqliteCache(settings.cache_path, settings.cache_max_mb, settings.cache_enabled)
        cache.invalidate(f"user:{args.name}")
        cache.close()
        empty_logs(settings)
        print("Removed")
    elif args.action == "rotate":
        token = principals.rotate(args.name, settings.data_dir)
        if token is None:
            raise ValueError("No such user")
        print(f"The old token no longer works. New token, shown only once: {token}")
    else:
        token = principals.add(args.name, args.groups.split(","), args.admin)
        print(f"Token, shown only once: {token}" if token else "Groups updated; the token is unchanged")
    audit(db, LOCAL_ADMIN, f"user.{args.action}")
    return 0


def backup_command(args, settings: Settings) -> int:
    db = Database(settings.db_path)
    count = backup(settings, db, args.file)
    audit(db, LOCAL_ADMIN, "backup", count=count)
    print(
        f"{count} documents written. The file holds their full text: keep it private, and delete it when documents must be gone."
    )
    return 0


def restore_command(args, settings: Settings) -> int:
    with exclusive(settings.data_dir):
        count = restore(settings, args.file, args.replace)
        db = Database(settings.db_path)
        Principals(db).ensure_local_admin(settings.data_dir)
        audit(db, LOCAL_ADMIN, "restore", count=count)
    print(f"{count} documents restored")
    return 0


def validate(args, settings: Settings) -> int:
    services = _services(settings)
    problems = [*services.pipeline.validate(), *services.graph.validate()]
    print("\n".join(problems) or "No problems found")
    return 1 if problems else 0


def stats(args, settings: Settings) -> int:
    services = _services(settings)
    with services.db.connect() as con:
        tables = ("documents", "chunks", "entities", "mentions", "assertions", "evidence")
        counts = {table: con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables}
    print(json.dumps({"index_version": services.db.index_version(), **counts, "cache": services.cache.stats()}, indent=2))
    return 0


def rebuild(args, settings: Settings) -> int:
    with exclusive(settings.data_dir):
        print(json.dumps(_services(settings).pipeline.rebuild(), indent=2))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="graphrag")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def command(name: str, run, help: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help)
        sub.set_defaults(run=run)
        return sub

    sub = command("serve", serve, "start the local web page and API")
    sub.add_argument("--dev", action="store_true", help=f"also accept the Vite development server on port {DEV_PORT}")
    sub.add_argument(
        "--container", action="store_true", help="listen on all interfaces; only inside a container, see docker-compose.yml"
    )
    sub = command("ingest", ingest, "add files, or all files in folders")
    sub.add_argument("paths", nargs="+", type=Path)
    sub.add_argument("--group", default="default", help="access group of the documents")
    sub = command("ask", ask, "answer one question as the local admin")
    sub.add_argument("question")
    sub.add_argument("--conversation", metavar="ID", help="continue this conversation, and store the question and answer in it")
    sub.add_argument("--mode", default="auto", choices=get_args(Mode))
    sub = command("chat", chat, "ask questions in a conversation as the local admin")
    sub.add_argument("--conversation", metavar="ID", help="continue this conversation instead of starting one")
    sub.add_argument("--mode", default="auto", choices=get_args(Mode))
    users = command("user", user, "manage users").add_subparsers(dest="action", required=True)
    sub = users.add_parser("add", help=f"add a user, or change the groups of one (also of {LOCAL_ADMIN})")
    sub.add_argument("name")
    sub.add_argument("--groups", default="default", help="comma-separated")
    sub.add_argument("--admin", action="store_true", help="may inspect and clear the cache")
    users.add_parser("remove").add_argument("name")
    users.add_parser("rotate", help="replace a user's token, for example after it leaked").add_argument("name")
    users.add_parser("list")
    command("backup", backup_command, "write the database and original files to a new tar file").add_argument("file", type=Path)
    sub = command("restore", restore_command, "load a backup")
    sub.add_argument("file", type=Path)
    sub.add_argument("--replace", action="store_true", help="overwrite the current data")
    command("validate", validate, "check the stored data")
    command("stats", stats, "show counts and cache use")
    command("rebuild", rebuild, "derive the graph again from the stored extractions")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    args = _parser().parse_args(argv)
    try:
        return args.run(args, Settings())
    except (ValueError, LLMError, OSError) as exc:
        # Settings errors would print the offending value, which can be a key.
        print(f"Error: {'invalid settings' if type(exc).__name__ == 'ValidationError' else exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
