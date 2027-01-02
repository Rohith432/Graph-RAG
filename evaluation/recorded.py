"""Replay extraction outputs that a model produced outside the application.

No API key was available while this project was built, so Claude agents answered the application's own extraction prompts
passage by passage, without seeing the gold files. Their raw outputs are stored in evaluation/recordings/<name>/ and go through
the same validation as a live provider. They show what the graph gains from better extraction. They are NOT measurements of a
provider's API: tokens, cost and latency of those runs are unknown.

  python -m evaluation.recorded export entities  <name> <dir>   # prompts for the agents, in batches
  python -m evaluation.recorded export relations <name> <dir>   # needs recorded entities
  python -m evaluation.recorded import entities|relations <name> <dir>   # *.out.jsonl -> recordings
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import jsonschema

from . import adapter  # noqa: F401  (puts backend/ on the path)

from graphrag.app import Extractors, assemble  # noqa: E402  isort: skip
from graphrag.cache.store import SqliteCache  # noqa: E402
from graphrag.config import Settings  # noqa: E402
from graphrag.db import Database  # noqa: E402
from graphrag.embeddings import make_embedder  # noqa: E402
from graphrag.extraction import entities as ent  # noqa: E402
from graphrag.extraction import relations as rel  # noqa: E402
from graphrag.generation import make_generator  # noqa: E402
from graphrag.graph.store import SqliteGraphStore  # noqa: E402
from graphrag.ingestion import make_parser  # noqa: E402
from graphrag.models import LLMResult, Usage  # noqa: E402
from graphrag.prompts import load  # noqa: E402
from graphrag.retrieval.engine import RetrievalEngine  # noqa: E402

ROOT = Path(__file__).parent / "recordings"
BATCH = 20


def prompt_key(user: str) -> str:
    """Hash of the prompt without its random marker."""
    marker = next(line for line in user.split("\n") if line.startswith("=== PASSAGE "))
    return hashlib.sha256(user.replace(marker, "===").encode()).hexdigest()


class RecordedLLM:
    provider = "recorded"

    def __init__(self, name: str):
        self.name = name
        self.data: dict[str, Any] = {}
        for path in sorted((ROOT / name).glob("*.jsonl")):
            for line in path.read_text().splitlines():
                row = json.loads(line)
                self.data[row["key"]] = row["data"]

    def model_for(self, tier: str) -> str:
        return self.name

    def complete_json(
        self, *, task: str, system: str, user: str, schema: dict, tier: str, max_output_tokens: int = 0
    ) -> LLMResult:
        data = self.data.get(prompt_key(user))
        if data is None:
            raise LookupError(f"no recording of this {task} prompt in {self.name}: export and record it first")
        return LLMResult(data=data, usage=Usage(provider=self.provider, model=self.name))


class Untitled:
    """Drops the document title: the recorded prompts did not hold one, and a prompt is found by its exact text."""

    def __init__(self, extractor: Any):
        self._extractor, self.fingerprint = extractor, extractor.fingerprint

    def extract(self, *args: Any, title: str | None = None) -> Any:
        return self._extractor.extract(*args)


def build_with(name: str):
    """A composition root with recorded extraction; everything else, including answers, stays offline."""

    def build(settings: Settings):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        db = Database(settings.db_path)
        cache = SqliteCache(settings.cache_path, settings.cache_max_mb, settings.cache_enabled)
        embedder, llm = make_embedder(settings, cache), RecordedLLM(name)
        graph = SqliteGraphStore(db, embedder, cache)
        return assemble(
            settings, db=db, cache=cache, embedder=embedder, llm=None, parser=make_parser(settings, cache), graph=graph,
            extractors=Extractors(
                Untitled(ent.make_entity_extractor(settings, cache, llm)), Untitled(rel.make_relation_extractor(settings, cache, llm))
            ),
            retriever=RetrievalEngine(settings, db, graph, embedder, cache), generator=make_generator(settings, None, graph),
        )  # fmt: skip

    return build


class _Capture(RecordedLLM):
    def __init__(self, name: str):
        super().__init__(name)
        self.wanted: list[dict[str, str]] = []

    def complete_json(self, *, user: str, **kwargs: Any) -> LLMResult:
        try:
            return super().complete_json(user=user, **kwargs)
        except LookupError:
            self.wanted.append({"key": prompt_key(user), "prompt": user})
            raise


def _chunks() -> dict[str, str]:
    from . import build_corpus

    settings = Settings(_env_file=None, data_dir=Path(tempfile.mkdtemp()))
    parser = make_parser(settings, SqliteCache(settings.data_dir / "c.db"))
    texts: dict[str, str] = {}
    for path in build_corpus.build(settings.data_dir / "corpus").values():
        for chunk in parser.chunk(path.name, parser.parse(path, path.name)[0]):
            texts.setdefault(chunk.sha256, chunk.text)
    return texts


def export(stage: str, name: str, out: Path) -> int:
    llm, cache = _Capture(name), SqliteCache(Path(tempfile.mkdtemp()) / "c.db")
    settings = Settings(_env_file=None)
    entities, relations = ent.make_entity_extractor(settings, cache, llm), rel.make_relation_extractor(settings, cache, llm)
    for text in _chunks().values():
        try:
            found = entities.extract(text)[0]
            if stage == "relations":
                relations.extract(text, found)
        except LookupError:
            if stage == "relations" and llm.wanted[-1]["prompt"].startswith("=== "):
                raise
    out.mkdir(parents=True, exist_ok=True)
    prompt = load(stage)
    (out / "INSTRUCTIONS.txt").write_text(
        f"{prompt.system}\n\nJSON schema of the answer:\n{json.dumps(prompt.schema, indent=1)}\n"
    )
    for i in range(0, len(llm.wanted), BATCH):
        text = "\n\n".join(f"##### ITEM {n}\n{w['prompt']}" for n, w in enumerate(llm.wanted[i : i + BATCH], i))
        (out / f"batch{i // BATCH:02}.txt").write_text(text + "\n")
    (out / "keys.json").write_text(json.dumps([w["key"] for w in llm.wanted]))
    return len(llm.wanted)


def import_(stage: str, name: str, out: Path) -> int:
    keys = json.loads((out / "keys.json").read_text())
    schema = load(stage).schema
    rows = {}
    for path in sorted(out.glob("*.out.jsonl")):
        for line in filter(None, path.read_text().splitlines()):
            row = json.loads(line)
            number = row.pop("item")
            jsonschema.validate(row, schema)
            rows[number] = {"key": keys[number], "data": row}
    if missing := sorted(set(range(len(keys))) - set(rows)):
        raise SystemExit(f"missing items: {missing}")
    (ROOT / name).mkdir(parents=True, exist_ok=True)
    with (ROOT / name / f"{stage}.jsonl").open("a") as file:
        file.writelines(json.dumps(rows[n], ensure_ascii=False) + "\n" for n in sorted(rows))
    return len(rows)


if __name__ == "__main__":
    action, stage, name, folder = sys.argv[1:]
    print({"export": export, "import": import_}[action](stage, name, Path(folder)), "items")
