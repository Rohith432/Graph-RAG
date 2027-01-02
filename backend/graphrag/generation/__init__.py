"""Turns a RetrievalResult into a cited answer or an abstention."""

from ..config import Settings
from ..interfaces import LLM, Generator, GraphStore
from .judge import make_judge
from .llm_generator import LLMGenerator
from .offline import OfflineGenerator

__all__ = ["make_generator"]


def make_generator(settings: Settings, llm: LLM | None, graph: GraphStore) -> Generator:
    return LLMGenerator(settings, llm, graph) if llm else OfflineGenerator(settings, graph, make_judge(settings))
