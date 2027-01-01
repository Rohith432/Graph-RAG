"""Text embedders (MiniLM ONNX, hashing fallback, OpenAI), all behind the per-text vector cache."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import time
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

import httpx
import numpy as np

from ..config import Settings
from ..interfaces import Embedder

log = logging.getLogger(__name__)

MINILM_FILES = {
    "model_quantized.onnx": "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
    "tokenizer.json": "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
}


def _normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return (matrix / np.maximum(norms, 1e-12)).astype(np.float32)


class _CachedEmbedder:
    name: str
    dim: int
    semantic: bool

    def __init__(self, cache):
        self.cache = cache

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """(n, dim) float32, L2-normalised. Each distinct text is computed once and cached by its SHA-256."""
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        hashes = [hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest() for text in texts]
        model = f"{self.name}/{self.dim}"
        vectors = self.cache.get_many_vectors(model, hashes)
        missing = {digest: text for digest, text in zip(hashes, texts, strict=True) if digest not in vectors}
        if missing:
            started = time.perf_counter()
            computed = self._compute(list(missing.values()))
            per_text = (time.perf_counter() - started) * 1000 / len(missing)
            fresh = dict(zip(missing, computed, strict=True))
            self.cache.put_vectors(model, fresh, compute_ms=per_text)
            vectors.update(fresh)
        return np.stack([vectors[digest] for digest in hashes])

    def _compute(self, texts: list[str]) -> np.ndarray:
        raise NotImplementedError


@lru_cache(maxsize=2)
def _load_minilm(directory: Path):
    """Verify and load once per process. The bytes that were hashed are the bytes that are loaded."""
    import onnxruntime as ort
    from tokenizers import Tokenizer

    data = {}
    for filename, expected in MINILM_FILES.items():
        data[filename] = (directory / filename).read_bytes()
        if hashlib.sha256(data[filename]).hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch for {filename}")
    tokenizer = Tokenizer.from_str(data["tokenizer.json"].decode())
    tokenizer.enable_truncation(max_length=256)
    tokenizer.no_padding()
    session = ort.InferenceSession(data["model_quantized.onnx"], providers=["CPUExecutionProvider"])
    return session, tokenizer


class MiniLMEmbedder(_CachedEmbedder):
    name = f"all-MiniLM-L6-v2-int8@{MINILM_FILES['model_quantized.onnx'][:12]}+mean256"
    dim = 384
    semantic = True
    batch_size = 8  # larger batches were slower on 2 CPUs

    def __init__(self, cache, directory: Path):
        super().__init__(cache)
        self.session, self.tokenizer = _load_minilm(Path(directory).resolve())

    def _compute(self, texts: list[str]) -> np.ndarray:
        # Lone surrogates can come out of PDF text; the tokenizer rejects them.
        clean = [text.encode("utf-8", "replace").decode() for text in texts]
        encoded = self.tokenizer.encode_batch(clean)
        order = sorted(range(len(texts)), key=lambda i: len(encoded[i].ids))  # similar lengths, little padding
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for start in range(0, len(order), self.batch_size):
            batch = order[start : start + self.batch_size]
            ids = np.zeros((len(batch), max(len(encoded[i].ids) for i in batch)), dtype=np.int64)
            mask = np.zeros_like(ids)
            for row, i in enumerate(batch):
                length = len(encoded[i].ids)
                ids[row, :length] = encoded[i].ids
                mask[row, :length] = 1
            hidden = self.session.run(
                ["last_hidden_state"], {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            )[0]
            weights = mask[:, :, None].astype(np.float32)
            out[batch] = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
        return _normalise(out)


class HashingEmbedder(_CachedEmbedder):
    """Signed feature hashing of words and character 3-5 grams. Lexical overlap only, no meaning."""

    name = "hashing-word-char35-v1"
    dim = 1024
    semantic = False

    def _compute(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            features: Counter[str] = Counter()
            for word in re.findall(r"\w+", text.lower()):
                features[f"w:{word}"] += 1
                padded = f" {word} "
                for n in (3, 4, 5):
                    features.update(f"c:{padded[i : i + n]}" for i in range(len(padded) - n + 1))
            for feature, count in features.items():
                digest = hashlib.blake2b(feature.encode("utf-8", "surrogatepass"), digest_size=8).digest()
                value = int.from_bytes(digest, "little")
                out[row, value % self.dim] += (1.0 if value >> 63 else -1.0) * (1.0 + math.log(count))
        return _normalise(out)  # text without any word stays a zero vector


class OpenAIEmbedder(_CachedEmbedder):
    name = "openai:text-embedding-3-small"
    dim = 1536
    semantic = True

    def __init__(self, cache, api_key):
        super().__init__(cache)
        self._key = api_key

    def _compute(self, texts: list[str]) -> np.ndarray:
        rows: list[list[float]] = []
        with httpx.Client(timeout=60) as client:
            for start in range(0, len(texts), 96):
                # Empty input is rejected by the API; very long input exceeds its per-item token limit.
                batch = [text[:8000] or " " for text in texts[start : start + 96]]
                response = client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers={"Authorization": f"Bearer {self._key.get_secret_value()}"},
                    json={"model": "text-embedding-3-small", "input": batch},
                )
                if response.status_code != 200:
                    raise RuntimeError(f"embedding request failed with HTTP {response.status_code}")
                rows += [item["embedding"] for item in sorted(response.json()["data"], key=lambda item: item["index"])]
        return _normalise(np.asarray(rows, dtype=np.float32))


def make_embedder(settings: Settings, cache) -> Embedder:
    """'auto' is MiniLM when its files are present and match the pinned hashes, otherwise hashing."""
    directory = Path(settings.model_dir) / "minilm"
    if settings.embedder == "openai":
        if settings.openai_api_key is None:
            raise ValueError("the openai embedder needs OPENAI_API_KEY")
        return OpenAIEmbedder(cache, settings.openai_api_key)
    if settings.embedder == "hashing":
        return HashingEmbedder(cache)
    try:
        return MiniLMEmbedder(cache, directory)
    except (OSError, ValueError) as error:
        if settings.embedder == "minilm":
            raise
        log.warning("MiniLM unavailable (%s); using the non-semantic hashing embedder", type(error).__name__)
        return HashingEmbedder(cache)
