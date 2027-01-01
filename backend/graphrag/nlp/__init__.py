"""One shared spaCy pipeline. Entity and relation extraction parse the same chunk, so results are memoised."""

from __future__ import annotations

import threading
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from spacy.language import Language
    from spacy.tokens import Doc

MODEL = "en_core_web_md"
# One lock for loading and parsing: spaCy pipelines are not documented as thread-safe, and the lock also stops
# two threads from parsing the same chunk twice.
_lock = threading.RLock()


@lru_cache(maxsize=1)
def _load() -> Language:
    import spacy

    return spacy.load(MODEL)


def get_nlp() -> Language:
    with _lock:
        return _load()


@lru_cache(maxsize=64)
def _parse(text: str) -> Doc:
    return _load()(text)


def parse(text: str) -> Doc:
    """The returned Doc is shared: treat it as read-only."""
    with _lock:
        return _parse(text)
