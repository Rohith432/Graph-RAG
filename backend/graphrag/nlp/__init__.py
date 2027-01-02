"""One shared spaCy pipeline. Entity and relation extraction parse the same chunk, so results are memoised."""

from __future__ import annotations

import re
import threading
from functools import lru_cache
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from spacy.language import Language
    from spacy.tokens import Doc

MODEL = "en_core_web_md"
# One lock for loading and parsing: spaCy pipelines are not documented as thread-safe, and the lock also stops
# two threads from parsing the same chunk twice.
_lock = threading.RLock()


# Paragraphs and list items are separate sentences; the parser alone glues a heading or bullet to what follows.
# So is the dateline of a press release ("LISBON, 4 May 2021 – Acme today ...").
_BREAK = re.compile(
    r"\n\s*\n|\n(?=[ \t]*(?:[-*•#|]|\d+[.)][ \t]))|(?m:^)[ \t]*[A-Z][^\n.;:–—]{2,45}\b\d{4}[ \t]*[–—-]+[ \t]+(?=\w)"
    r"|\n(?=[\w-]+(?:\.[\w-]+)*\[\d+\][\w.\[\]-]*:[ \t])"
)
# A JSON or YAML key path such as "parts[2].note:", which ingestion puts before each value.
_KEY = r"[\w-]+(?:\.[\w-]+)*\[\d+\][\w.\[\]-]*:[ \t]"
# Markdown marks and key paths are not words. Blanks of the same length keep every character offset.
_MARKUP = re.compile(rf"(?m)^{_KEY}|" r"^[ \t]*(?:[-*•]|#{1,6})(?=[ \t])|\*+|(?<!\w)_+(?=\w)|(?<=[\w.,!?])_+(?!\w)|`+")


@lru_cache(maxsize=1)
def _load() -> Language:
    import spacy

    return spacy.load(MODEL)


def get_nlp() -> Language:
    with _lock:
        return _load()


@lru_cache(maxsize=64)
def _parse(text: str) -> Doc:
    from spacy.tokens import Doc

    plain = _MARKUP.sub(lambda m: " " * len(m[0]), text)
    cuts = [0, *(m.end() for m in _BREAK.finditer(text)), len(text)]
    parts = [plain[a:b] for a, b in zip(cuts, cuts[1:], strict=False) if a < b]
    return Doc.from_docs([_load()(part) for part in parts], ensure_whitespace=False) if len(parts) > 1 else _load()(plain)


def parse(text: str) -> Doc:
    """The returned Doc is shared: treat it as read-only. Its offsets are those of `text`; markup characters are blanked."""
    with _lock:
        return _parse(text)


# Common given names from many languages. Their mean vector tells names of people from invented brand names.
_GIVEN_NAMES = (
    "John Mary David Anna Peter Maria Ahmed Fatima Wei Priya Raj Carlos Sofia Ivan Olga Lars Ingrid Kenji Yuki Kwame Amina "
    "Pierre Claire Hans Greta Marco Giulia Pavel Elena Sean Siobhan Omar Leila Michael Sarah Daniel Emma Thomas Laura Diego "
    "Lucia Mehmet Ayse Nguyen Chen Ali Hassan Ana Jan Eva"
).split()


_PLACES = (
    "London Paris Berlin Lisbon Oslo Dublin Madrid Chicago Boston Toronto Sydney Tokyo Mumbai Cairo Lagos Lima Vienna Prague Hamburg "
    "Leeds Glasgow Norway Portugal Kenya Brazil Texas Ontario Yorkshire Bavaria Seville Nairobi Auckland Denver Porto Geneva"
).split()


@lru_cache(maxsize=2)
def _centre(words: tuple[str, ...]) -> Any:
    vocab = _load().vocab
    total = sum(vocab[n].vector / (vocab[n].vector_norm or 1.0) for n in words)
    return total / float((total @ total) ** 0.5)


def _score(word: str, words: list[str]) -> float | None:
    with _lock:
        lexeme = _load().vocab[word]
        return float(lexeme.vector @ _centre(tuple(words))) / lexeme.vector_norm if lexeme.vector_norm else None


@lru_cache(maxsize=4096)
def given_name_score(word: str) -> float | None:
    """Cosine to the average given name: above 0.33 is typical of given names, below 0.2 of other words. None if unknown."""
    return _score(word, _GIVEN_NAMES)


@lru_cache(maxsize=4096)
def place_score(word: str) -> float | None:
    """Cosine to the average city or country: above 0.2 is usual for places. None if unknown."""
    return _score(word, _PLACES)
