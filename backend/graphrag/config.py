"""All settings. Read from environment (prefix GRAPHRAG_) or a local .env file."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GRAPHRAG_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    host: str = "127.0.0.1"
    port: int = 8000

    # LLM. "offline" needs no key and makes no network calls.
    provider: Literal["offline", "anthropic", "openai", "google", "xai", "openrouter"] = "offline"
    model_small: str = ""  # empty = default from llm/models.json
    model_medium: str = ""
    model_large: str = ""
    anthropic_api_key: SecretStr | None = Field(None, validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: SecretStr | None = Field(None, validation_alias="OPENAI_API_KEY")
    google_api_key: SecretStr | None = Field(None, validation_alias="GOOGLE_API_KEY")
    xai_api_key: SecretStr | None = Field(None, validation_alias="XAI_API_KEY")
    openrouter_api_key: SecretStr | None = Field(None, validation_alias="OPENROUTER_API_KEY")

    # Embeddings: "auto" = MiniLM ONNX if fetched, else hashing
    embedder: Literal["auto", "minilm", "hashing", "openai"] = "auto"
    model_dir: Path = Path("models")

    # Ingestion limits
    max_upload_mb: int = 25
    max_pages: int = 500
    max_ocr_pages: int = 50
    max_chars: int = 5_000_000
    chunk_tokens: int = 220
    chunk_overlap_sentences: int = 1

    # Retrieval (starting values from research R5; checked on the dev split and public samples, experiments/retrieval_tuning.json)
    top_k: int = 10
    rrf_k: int = 60
    ppr_damping: float = 0.5
    ppr_passage_weight: float = 1.0  # all first-hop chunks together, relative to all linked entities
    max_seeds: int = 5
    max_hops: int = 3
    context_tokens: int = 6000
    abstain_dense: float = 0.30
    abstain_coverage: float = 0.34
    understand: bool = True  # repair and rephrase a question before the search; off = search the words as typed
    judge: bool = True  # let the local answer model (models/reranker) choose sentences when the rules find none

    # Conversations
    history_turns: int = 6  # earlier turns considered when a question depends on them
    conversation_days: int = 30  # deleted this long after the last turn; 0 keeps them until deleted by hand
    max_facts: int = 50

    # Cache
    cache_max_mb: int = 512
    answer_ttl_s: int = 86_400
    cache_enabled: bool = True

    @property
    def db_path(self) -> Path:
        return self.data_dir / "graphrag.db"

    @property
    def cache_path(self) -> Path:
        return self.data_dir / "cache.db"
