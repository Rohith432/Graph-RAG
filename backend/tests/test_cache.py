import os
import sqlite3
import stat
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from graphrag.cache import store
from graphrag.cache.store import SqliteCache
from graphrag.config import Settings
from graphrag.embeddings import MINILM_FILES, make_embedder

MODELS = Path(__file__).resolve().parents[2] / "models"


@pytest.fixture
def cache(tmp_path):
    return SqliteCache(tmp_path / "cache.db")


def counter(value):
    calls = []

    def compute():
        calls.append(1)
        return value

    return compute, calls


def test_concurrent_requests_compute_once(cache):
    calls = []
    barrier = threading.Barrier(8)
    results = []

    def compute():
        calls.append(1)
        time.sleep(0.05)
        return {"n": 1}

    def run():
        barrier.wait()
        results.append(cache.get_or_compute("entities", {"k": 1}, compute))

    threads = [threading.Thread(target=run) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1
    assert sorted(hit for _, hit in results) == [False] + [True] * 7
    assert not cache._flights


def test_exceptions_are_not_cached(cache):
    def fail():
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        cache.get_or_compute("entities", {"k": 1}, fail)
    assert cache.get_or_compute("entities", {"k": 1}, lambda: 2) == (2, False)


def test_callers_cannot_corrupt_cached_values(cache):
    first, _ = cache.get_or_compute("parse", {"k": 1}, lambda: {"a": [1]})
    first["a"].append(2)
    second = cache.get("parse", {"k": 1})
    second["a"].append(3)
    assert cache.get("parse", {"k": 1}) == {"a": [1]}


def test_ttl(cache):
    cache.put("answer", {"q": 1}, "x", ttl=0.05)
    assert cache.get("answer", {"q": 1}) == "x"
    time.sleep(0.06)
    assert cache.get("answer", {"q": 1}) is None
    cache.put("answer", {"q": 2}, "y", ttl=-1)
    assert cache.cleanup()["expired"] == 1


def test_dependency_invalidation(cache):
    cache.put("retrieval", {"q": 1}, 1, deps=["doc:a", "doc:b"])
    cache.put("retrieval", {"q": 2}, 2, deps=["doc:b"], scope="other")
    cache.put("retrieval", {"q": 3}, 3, deps=["doc:c"])
    assert cache.get("retrieval", {"q": 1}) == 1  # now also held in memory
    assert cache.invalidate("doc:b") == 2
    assert cache.get("retrieval", {"q": 1}) is None
    assert cache.get("retrieval", {"q": 3}) == 3


def test_result_computed_across_an_invalidation_is_not_stored(cache):
    def compute():
        cache.invalidate("doc:a")
        return 1

    assert cache.get_or_compute("retrieval", {}, compute, deps=["doc:a"]) == (1, False)
    assert cache.get("retrieval", {}) is None


def test_invalidation_by_another_instance_reaches_memory(cache, tmp_path):
    cache.put("retrieval", {}, 1, deps=["doc:a"])
    assert cache.get("retrieval", {}) == 1
    SqliteCache(tmp_path / "cache.db").invalidate("doc:a")
    assert cache.get("retrieval", {}) is None


def test_scope_isolation(cache):
    cache.put("answer", {"q": 1}, "public", scope="public")
    assert cache.get("answer", {"q": 1}, scope="hr") is None
    assert cache.get("answer", {"q": 1}) is None
    assert cache.get_or_compute("answer", {"q": 1}, lambda: "hr", scope="hr") == ("hr", False)
    assert cache.get("answer", {"q": 1}, scope="public") == "public"


def test_version_bump(cache, monkeypatch):
    cache.put("relations", {"k": 1}, 1)
    cache.put_vectors("m", {"h": np.ones(2)})
    monkeypatch.setitem(store.STAGE_VERSIONS, "relations", 2)
    monkeypatch.setitem(store.STAGE_VERSIONS, "embedding", 2)
    assert cache.get("relations", {"k": 1}) is None
    assert cache.get_many_vectors("m", ["h"]) == {}


def test_size_limit_evicts_least_recently_used(tmp_path):
    cache = SqliteCache(tmp_path / "c.db", max_mb=0.01, cleanup_every=10_000)
    for i in range(8):
        cache.put("parse", {"i": i}, "x" * 1000)
    assert cache.get("parse", {"i": 0}) is not None  # recently used, so it survives
    for i in range(8, 40):
        cache.put("parse", {"i": i}, "x" * 1000)
        assert cache.get("parse", {"i": 0}) is not None
    assert cache.stats()["parse"]["bytes"] <= cache.max_bytes
    cache.cleanup()
    assert cache.stats()["parse"]["bytes"] <= cache.max_bytes * 0.9
    assert cache.get("parse", {"i": 1}) is None
    assert cache.get("parse", {"i": 39}) is not None


def test_memory_layer_is_bounded(tmp_path):
    cache = SqliteCache(tmp_path / "c.db", mem_mb=0.005)
    for i in range(20):
        cache.put("parse", {"i": i}, "x" * 1000)
    assert 0 < cache._mem_bytes <= cache._mem_max
    assert cache.get("parse", {"i": 0}) == "x" * 1000  # still on disk


@pytest.mark.parametrize("bad", ["{not json", b"not zlib"])
def test_corrupt_row_is_a_miss_and_is_removed(tmp_path, bad):
    SqliteCache(tmp_path / "c.db").put("entities", {"k": 1}, 1)
    with sqlite3.connect(tmp_path / "c.db") as con:
        con.execute("UPDATE entries SET value=?", (bad,))
    cache = SqliteCache(tmp_path / "c.db")
    assert cache.get("entities", {"k": 1}) is None
    assert cache.entries() == []


def test_corrupt_vector_is_removed(tmp_path):
    SqliteCache(tmp_path / "c.db").put_vectors("m", {"h": np.ones(4)})
    with sqlite3.connect(tmp_path / "c.db") as con:
        con.execute("UPDATE vectors SET value=x'0102'")
    cache = SqliteCache(tmp_path / "c.db")
    assert cache.get_many_vectors("m", ["h"]) == {}
    assert cache.entries() == []


def test_persistence_stats_and_metadata(tmp_path):
    path = tmp_path / "c.db"
    first = SqliteCache(path)
    big = {"_llm": True, "text": "abc " * 5000}
    first.get_or_compute("entities", {"k": 1}, lambda: (time.sleep(0.01), big)[1])
    first.get_or_compute("parse", {"k": 1}, lambda: {"_llm": True})
    first.close()
    second = SqliteCache(path)
    assert second.get_or_compute("entities", {"k": 1}, pytest.fail) == (big, True)
    assert second.get("parse", {"k": 1}) == {"_llm": True}
    stats = second.stats()
    assert stats["entities"]["hits"] == 1 and stats["entities"]["misses"] == 1
    assert stats["entities"]["hit_rate"] == 0.5
    assert stats["entities"]["saved_ms"] >= 10
    assert stats["entities"]["avoided_llm_calls"] == 1
    assert stats["parse"]["avoided_llm_calls"] == 0  # not an LLM stage
    assert stats["entities"]["bytes"] < 1000  # compressed
    assert all("value" not in entry for entry in second.entries())
    assert second.entries("entities")[0]["hits"] == 1
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert second.clear("entities") == 1
    assert second.clear() == 1


def test_disabled_mode(tmp_path):
    cache = SqliteCache(tmp_path / "c.db", enabled=False)
    compute, calls = counter(1)
    assert cache.get_or_compute("parse", {}, compute) == (1, False)
    assert cache.get_or_compute("parse", {}, compute) == (1, False)
    cache.put("parse", {}, 1)
    cache.put_vectors("m", {"h": np.ones(2)})
    assert cache.get("parse", {}) is None
    assert cache.get_many_vectors("m", ["h"]) == {}
    assert len(calls) == 2
    assert cache.stats()["parse"]["misses"] == 3
    assert cache.entries() == []


def test_vector_round_trip(tmp_path):
    vectors = {f"h{i}": np.arange(4, dtype=np.float32) + i for i in range(1200)}
    SqliteCache(tmp_path / "c.db").put_vectors("m/4", vectors, compute_ms=2.0)
    cache = SqliteCache(tmp_path / "c.db")
    for _ in range(2):  # SQLite, then memory
        found = cache.get_many_vectors("m/4", [*vectors, "absent"])
        assert len(found) == 1200
        assert found["h7"].dtype == np.float32 and np.array_equal(found["h7"], vectors["h7"])
        assert not found["h7"].flags.writeable
    assert cache.get_many_vectors("other/4", ["h0"]) == {}
    stats = cache.stats()["embedding"]
    assert (stats["entries"], stats["bytes"], stats["hits"], stats["misses"]) == (1200, 1200 * 16, 2400, 3)
    assert stats["saved_ms"] == 4800


def check_embedder(embedder):
    texts = ["Acme bought Beta Labs in 2020.", "Beta Labs was acquired by Acme.", "Rain is likely tomorrow.", ""]
    vectors = embedder.embed(texts + texts[:1])
    assert vectors.shape == (5, embedder.dim) and vectors.dtype == np.float32
    assert np.allclose(np.linalg.norm(vectors[:3], axis=1), 1, atol=1e-5)
    assert np.array_equal(vectors[0], vectors[4])
    assert np.array_equal(vectors, embedder.embed(texts + texts[:1]))
    assert vectors[0] @ vectors[1] > vectors[0] @ vectors[2]
    assert embedder.embed([]).shape == (0, embedder.dim)


def test_hashing_embedder(cache):
    embedder = make_embedder(Settings(embedder="hashing"), cache)
    assert not embedder.semantic
    check_embedder(embedder)
    assert cache.stats()["embedding"]["entries"] == 4


@pytest.mark.skipif(not all((MODELS / "minilm" / name).exists() for name in MINILM_FILES), reason="model not fetched")
def test_minilm_embedder(cache):
    embedder = make_embedder(Settings(embedder="auto", model_dir=MODELS), cache)
    assert embedder.semantic and embedder.dim == 384
    check_embedder(embedder)
    long = embedder.embed(["word " * 2000])
    assert long.shape == (1, 384)


def test_auto_falls_back_on_missing_or_altered_files(cache, tmp_path):
    assert not make_embedder(Settings(model_dir=tmp_path), cache).semantic
    (tmp_path / "minilm").mkdir()
    for name in MINILM_FILES:
        (tmp_path / "minilm" / name).write_bytes(b"tampered")
    assert not make_embedder(Settings(model_dir=tmp_path), cache).semantic
    with pytest.raises(ValueError):
        make_embedder(Settings(embedder="minilm", model_dir=tmp_path), cache)


def test_openai_needs_a_key(cache):
    with pytest.raises(ValueError):
        make_embedder(Settings(embedder="openai", OPENAI_API_KEY=None), cache)


def test_invalidating_a_text_hash_drops_its_vectors(tmp_path):
    cache = SqliteCache(tmp_path / "c.db")
    cache.put_vectors("m", {"aa": np.ones(4, np.float32), "bb": np.ones(4, np.float32)})
    assert set(cache.get_many_vectors("m", ["aa", "bb"])) == {"aa", "bb"}
    cache.invalidate("sha:aa")
    assert set(cache.get_many_vectors("m", ["aa", "bb"])) == {"bb"}
