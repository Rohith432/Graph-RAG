"""Provider-neutral LLM access. Untested against the live services: no API key was available during development."""

from ..config import Settings
from ..db import Database
from .client import HttpLLM, LLMError
from .ledger import collect_usage, usage_report

__all__ = ["HttpLLM", "LLMError", "collect_usage", "make_llm", "usage_report"]


def make_llm(settings: Settings, db: Database) -> HttpLLM | None:
    return None if settings.provider == "offline" else HttpLLM(settings, db)
