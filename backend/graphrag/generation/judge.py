"""How well does a sentence answer a question? A small cross-encoder (ms-marco-MiniLM-L-6-v2) that runs on the CPU.

It reads question and sentence together, so "cutting begins in December" can answer "when to harvest". It is good at telling a
passage on the topic from one that is not, and weak at noticing that a passage on the topic does not hold the answer. Its
score therefore never stands alone: names, years and the kind of answer are checked by rules (offline.py)."""

from __future__ import annotations

import hashlib
import logging
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import Settings

log = logging.getLogger(__name__)
FILES = {
    "model.onnx": "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}
BATCH = 8


class Judge:
    name = f"ms-marco-MiniLM-L-6-v2@{FILES['model.onnx'][:12]}"

    def __init__(self, directory: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        data = {}
        for filename, expected in FILES.items():
            data[filename] = (directory / filename).read_bytes()
            if hashlib.sha256(data[filename]).hexdigest() != expected:
                raise ValueError(f"SHA-256 mismatch for {filename}")
        self._tokenizer = Tokenizer.from_str(data["tokenizer.json"].decode())
        self._tokenizer.enable_truncation(max_length=256)
        self._tokenizer.enable_padding()
        self._session = ort.InferenceSession(data["model.onnx"], providers=["CPUExecutionProvider"])

    def scores(self, question: str, texts: list[str]) -> np.ndarray:
        """One number per text, higher is better; about -11 (unrelated) to 10."""
        out = np.zeros(len(texts), dtype=np.float32)
        clean = [(question, t.encode("utf-8", "replace").decode()) for t in texts]
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # similar lengths, little padding
        for start in range(0, len(order), BATCH):
            batch = order[start : start + BATCH]
            encoded = self._tokenizer.encode_batch([clean[i] for i in batch])
            feed = {
                "input_ids": [e.ids for e in encoded],
                "attention_mask": [e.attention_mask for e in encoded],
                "token_type_ids": [e.type_ids for e in encoded],
            }
            arrays = {k: np.array(v, dtype=np.int64) for k, v in feed.items()}
            out[batch] = self._session.run(None, arrays)[0].reshape(-1)
        return out


@lru_cache(maxsize=2)
def _load(directory: Path) -> Judge:
    return Judge(directory)


def make_judge(settings: Settings) -> Judge | None:
    directory = (Path(settings.model_dir) / "reranker").resolve()
    if not settings.judge or not all((directory / f).is_file() for f in FILES):
        return None
    try:
        return _load(directory)
    except (OSError, ValueError, RuntimeError) as error:
        log.warning("answer model not used: %s", error)
        return None
