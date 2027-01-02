"""Loading the evaluation corpus and gold files, and the text normalisation shared by validation and scoring."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from functools import cache
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
SOURCES = ROOT / "corpus" / "sources"
GOLD = ROOT / "gold"
_suite = ROOT


def use_suite(path: Path) -> None:
    """From now on read documents, sources and gold files from `path`, which is laid out like evaluation/."""
    global _suite
    _suite = path.resolve()
    source_text.cache_clear()
    _name_index.cache_clear()


def suite() -> Path:
    return _suite


def sources() -> Path:
    return _suite / "corpus" / "sources"


def gold_file(name: str) -> Path:
    return _suite / "gold" / f"{name}.jsonl"


def gold_rows(name: str) -> list[dict[str, Any]]:
    """Rows of one gold file; none if the suite does not have it, for example because it has one split only."""
    return read_jsonl(gold_file(name)) if gold_file(name).exists() else []


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def documents() -> dict[str, dict[str, Any]]:
    return {row["id"]: row for row in read_jsonl(_suite / "corpus" / "documents.jsonl")}


@cache
def source_text(source: str) -> str:
    """The text a reader sees: the committed source, with HTML tags removed."""
    raw = (sources() / source).read_text(encoding="utf-8")
    if not source.endswith(".html"):
        return raw
    soup = BeautifulSoup(raw, "html.parser")
    for block in soup.find_all(["p", "h1", "h2", "tr", "blockquote", "div", "title", "footer", "nav"]):
        block.append("\n")
    for cell in soup.find_all(["td", "th"]):
        cell.append(" | ")
    return soup.get_text()


def normalise(text: str) -> str:
    """Lower-case words and numbers joined by single spaces, so labels survive reformatting and line wrapping."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"\w+", text.replace("_", " ")))


def file_hash(*paths: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


@cache
def _name_index() -> dict[tuple[str, ...], frozenset[str]]:
    index: dict[tuple[str, ...], set[str]] = {}
    for row in gold_rows("clusters"):
        surname = [row["name"].split()[-1]] if row["type"] == "PERSON" else []
        for name in [row["name"], *row["aliases"], *surname]:
            index.setdefault(tuple(normalise(name).split()), set()).add(row["id"])
    return {words: frozenset(ids) for words, ids in index.items()}


def named_entities(text: str) -> list[frozenset[str]]:
    """Gold clusters named in a text, longest name first. A name shared by several clusters ("Lindqvist") gives all of them."""
    index, words = _name_index(), normalise(text).split()
    longest, found, at = max(map(len, index)), [], 0
    while at < len(words):
        for size in range(min(longest, len(words) - at), 0, -1):
            if ids := index.get(tuple(words[at : at + size])):
                found.append(ids)
                at += size
                break
        else:
            at += 1
    return list(dict.fromkeys(found))
