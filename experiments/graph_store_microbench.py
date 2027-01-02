"""Micro-benchmark of embedded / in-memory graph stores on one synthetic property graph.

Usage:  python graph_store_microbench.py            # all stores, writes the JSON next to this file
        python graph_store_microbench.py --one kuzu DATA_DIR WORK_DIR   (internal)

Needs: kuzu real_ladybug ladybug falkordblite duckdb networkx igraph (missing ones are reported, not faked).
Each store runs in its own process, REPEATS times; the summary is the median across repeats.
Only synthetic data is used. Scale is small (20k nodes / 80k edges): do not extrapolate.
"""
import csv, gc, hashlib, importlib, importlib.metadata as md, json, os, pickle, platform, random
import resource, shutil, sqlite3, statistics, subprocess, sys, tempfile, time

N_NODES, N_EDGES, N_DOCS, N_SEEDS, N_INCR, N_DEL, REPEATS, SEED = 20_000, 80_000, 100, 200, 1_000, 5, 3, 42


def make_data():
    r = random.Random(SEED)
    block = N_NODES // N_DOCS
    words = "graph entity relation claim report system policy market model study".split()
    text = lambda n: " ".join(r.choice(words) for _ in range(n))
    nodes = [(i, f"entity-{i}", r.choice(["PERSON", "ORG", "CONCEPT", "PLACE"]), text(12)) for i in range(N_NODES)]

    def edge(eid):
        d = r.randrange(N_DOCS)
        a = d * block + r.randrange(block)
        b = d * block + r.randrange(block) if r.random() < 0.8 else r.randrange(N_NODES)
        while b == a:
            b = r.randrange(N_NODES)
        return (a, b, eid, d, r.choice(["WORKS_FOR", "PART_OF", "CAUSES", "USES"]), round(r.random(), 3), text(15))

    edges = [edge(i) for i in range(N_EDGES)]
    extra = [edge(N_EDGES + i) for i in range(N_INCR)]
    return {"nodes": nodes, "edges": edges, "extra": extra,
            "seeds": r.sample(range(N_NODES), N_SEEDS), "del_docs": r.sample(range(N_DOCS), N_DEL)}


def timed(fn):
    t = time.perf_counter()
    out = fn()
    return (time.perf_counter() - t), out


def du(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    return sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(path) for f in fs)


# ---------------------------------------------------------------- adapters
# Each provides: load(data), checkpoint(), disk_bytes(), two_hop(seed)->set (seed excluded),
# insert(edges), delete_doc(doc) (edges of doc, then endpoints left with no edges), counts().

class KuzuLike:
    """kuzu and its LadybugDB forks share the API."""

    def __init__(self, work, data_dir, module):
        self.m = importlib.import_module(module)
        self.work, self.data_dir = work, data_dir
        os.makedirs(work)
        self.db = self.m.Database(os.path.join(work, "g.db"))
        self.c = self.m.Connection(self.db)

    def q(self, s, p=None):
        return self.c.execute(s, p or {})

    def load(self, data):
        self.q("CREATE NODE TABLE Entity(id INT64, name STRING, type STRING, descr STRING, PRIMARY KEY(id))")
        self.q("CREATE REL TABLE REL(FROM Entity TO Entity, eid INT64, doc INT64, type STRING, weight DOUBLE, quote STRING)")
        self.q(f"COPY Entity FROM '{self.data_dir}/nodes.csv'")
        self.q(f"COPY REL FROM '{self.data_dir}/edges.csv'")

    def checkpoint(self):
        self.q("CHECKPOINT")

    def disk_bytes(self):
        return du(self.work)

    def rows(self, res):
        out = []
        while res.has_next():
            out.append(res.get_next()[0])
        return out

    def two_hop(self, s):
        return set(self.rows(self.q(
            "MATCH (a:Entity {id:$s})-[:REL*1..2]-(b:Entity) WHERE b.id <> $s RETURN DISTINCT b.id", {"s": s})))

    def two_hop_alt(self, s):  # same result, written as two fixed-length joins
        return set(self.rows(self.q(
            "MATCH (a:Entity {id:$s})-[:REL]-(b:Entity) WHERE b.id <> $s RETURN b.id "
            "UNION MATCH (a:Entity {id:$s})-[:REL]-(:Entity)-[:REL]-(b:Entity) WHERE b.id <> $s RETURN b.id", {"s": s})))

    def insert(self, edges):
        self.q("BEGIN TRANSACTION")
        st = self.c.prepare("MATCH (a:Entity {id:$a}), (b:Entity {id:$b}) "
                            "CREATE (a)-[:REL {eid:$e, doc:$d, type:$t, weight:$w, quote:$qt}]->(b)")
        for a, b, e, d, t, w, qt in edges:
            self.c.execute(st, {"a": a, "b": b, "e": e, "d": d, "t": t, "w": w, "qt": qt})
        self.q("COMMIT")

    def delete_doc(self, d):
        self.q("BEGIN TRANSACTION")
        ids = self.rows(self.q("MATCH (a:Entity)-[r:REL]->(b:Entity) WHERE r.doc=$d "
                               "UNWIND [a.id, b.id] AS i RETURN DISTINCT i", {"d": d}))
        self.q("MATCH (:Entity)-[r:REL]->(:Entity) WHERE r.doc=$d DELETE r", {"d": d})
        self.q("MATCH (n:Entity) WHERE n.id IN $ids AND NOT EXISTS { MATCH (n)-[:REL]-(:Entity) } DELETE n", {"ids": ids})
        self.q("COMMIT")

    def counts(self):
        return (self.rows(self.q("MATCH (n:Entity) RETURN count(*)"))[0],
                self.rows(self.q("MATCH (:Entity)-[r:REL]->(:Entity) RETURN count(*)"))[0])


class SQL:
    CTE = """WITH RECURSIVE h(id, d) AS (
        VALUES(?, 0)
        UNION SELECT e.dst, h.d+1 FROM h JOIN edges e ON e.src = h.id WHERE h.d < 2
        UNION SELECT e.src, h.d+1 FROM h JOIN edges e ON e.dst = h.id WHERE h.d < 2)
        SELECT DISTINCT id FROM h WHERE id <> ?"""

    def two_hop(self, s):
        return {r[0] for r in self.c.execute(self.CTE, (s, s)).fetchall()}

    def delete_doc(self, d):
        c = self.c
        c.execute("BEGIN")
        c.execute("CREATE TEMP TABLE t AS SELECT src AS id FROM edges WHERE doc=? UNION SELECT dst FROM edges WHERE doc=?", (d, d))
        c.execute("DELETE FROM edges WHERE doc=?", (d,))
        c.execute("DELETE FROM nodes WHERE id IN (SELECT id FROM t) "
                  "AND NOT EXISTS (SELECT 1 FROM edges WHERE src=nodes.id) "
                  "AND NOT EXISTS (SELECT 1 FROM edges WHERE dst=nodes.id)")
        c.execute("DROP TABLE t")
        c.execute("COMMIT")

    def insert(self, edges):
        self.c.execute("BEGIN")
        for e in edges:
            self.c.execute("INSERT INTO edges VALUES (?,?,?,?,?,?,?)", e)
        self.c.execute("COMMIT")

    def counts(self):
        return tuple(self.c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("nodes", "edges"))

    def schema(self):
        self.c.execute("CREATE TABLE nodes(id BIGINT PRIMARY KEY, name TEXT, type TEXT, descr TEXT)")
        self.c.execute("CREATE TABLE edges(src BIGINT, dst BIGINT, eid BIGINT, doc BIGINT, type TEXT, weight DOUBLE, quote TEXT)")

    def indexes(self):
        for s in ("ix_src ON edges(src,dst)", "ix_dst ON edges(dst,src)", "ix_doc ON edges(doc)"):
            self.c.execute("CREATE INDEX " + s)


class SQLite(SQL):
    def __init__(self, work, data_dir):
        os.makedirs(work)
        self.work = work
        self.c = sqlite3.connect(os.path.join(work, "g.sqlite"), isolation_level=None)
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=FULL")

    def load(self, data):
        self.c.execute("BEGIN")
        self.schema()
        self.c.executemany("INSERT INTO nodes VALUES (?,?,?,?)", data["nodes"])
        self.c.executemany("INSERT INTO edges VALUES (?,?,?,?,?,?,?)", data["edges"])
        self.indexes()
        self.c.execute("COMMIT")

    def checkpoint(self):
        self.c.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def disk_bytes(self):
        return du(self.work)


class DuckDB(SQL):
    # DuckDB takes the two union branches inside one recursive member
    CTE = """WITH RECURSIVE h(id, d) AS (
        SELECT ?::BIGINT, 0
        UNION SELECT CASE WHEN e.src = h.id THEN e.dst ELSE e.src END, h.d+1
              FROM h JOIN edges e ON (e.src = h.id OR e.dst = h.id) WHERE h.d < 2)
        SELECT DISTINCT id FROM h WHERE id <> ?"""
    JOIN = """WITH n1 AS (SELECT dst AS id FROM edges WHERE src = $s UNION SELECT src FROM edges WHERE dst = $s)
        SELECT id FROM (SELECT id FROM n1
          UNION SELECT e.dst FROM n1 JOIN edges e ON e.src = n1.id
          UNION SELECT e.src FROM n1 JOIN edges e ON e.dst = n1.id) WHERE id <> $s"""

    def __init__(self, work, data_dir):
        import duckdb
        os.makedirs(work)
        self.work, self.data_dir = work, data_dir
        self.c = duckdb.connect(os.path.join(work, "g.duckdb"))

    def load(self, data):
        self.schema()
        self.c.execute(f"COPY nodes FROM '{self.data_dir}/nodes.csv' (HEADER false)")
        self.c.execute(f"COPY edges FROM '{self.data_dir}/edges.csv' (HEADER false)")
        self.indexes()

    def two_hop_alt(self, s):
        return {r[0] for r in self.c.execute(self.JOIN, {"s": s}).fetchall()}

    def checkpoint(self):
        self.c.execute("CHECKPOINT")

    def disk_bytes(self):
        return du(self.work)


class FalkorLite:
    def __init__(self, work, data_dir):
        from redislite.falkordb_client import FalkorDB
        os.makedirs(work)
        self.work = work
        self.db = FalkorDB(os.path.join(work, "g.rdb"))
        self.g = self.db.select_graph("g")

    def q(self, s, p=None):
        return self.g.query(s, p).result_set

    def load(self, data):
        self.q("CREATE INDEX FOR (n:Entity) ON (n.id)")
        for i in range(0, N_NODES, 2000):
            self.q("UNWIND $rows AS r CREATE (:Entity {id:r[0], name:r[1], type:r[2], descr:r[3]})",
                   {"rows": [list(x) for x in data["nodes"][i:i + 2000]]})
        self.insert(data["edges"])

    def insert(self, edges):  # batched UNWIND; each batch is its own atomic query
        for i in range(0, len(edges), 2000):
            self.q("UNWIND $rows AS r MATCH (a:Entity {id:r[0]}), (b:Entity {id:r[1]}) "
                   "CREATE (a)-[:REL {eid:r[2], doc:r[3], type:r[4], weight:r[5], quote:r[6]}]->(b)",
                   {"rows": [list(x) for x in edges[i:i + 2000]]})

    def checkpoint(self):
        self.db.client.save()

    def disk_bytes(self):
        return du(os.path.join(self.work, "g.rdb"))

    def two_hop(self, s):
        return {r[0] for r in self.q(
            "MATCH (a:Entity {id:$s})-[:REL*1..2]-(b:Entity) WHERE b.id <> $s RETURN DISTINCT b.id", {"s": s})}

    def delete_doc(self, d):  # three queries: not one transaction
        ids = [r[0] for r in self.q("MATCH (a)-[r:REL]->(b) WHERE r.doc=$d UNWIND [a.id,b.id] AS i RETURN DISTINCT i", {"d": d})]
        self.q("MATCH ()-[r:REL]->() WHERE r.doc=$d DELETE r", {"d": d})
        self.q("UNWIND $ids AS i MATCH (n:Entity {id:i}) OPTIONAL MATCH (n)-[r:REL]-() "
               "WITH n, count(r) AS deg WHERE deg = 0 DELETE n", {"ids": ids})

    def counts(self):
        return (self.q("MATCH (n:Entity) RETURN count(*)")[0][0], self.q("MATCH ()-[r:REL]->() RETURN count(r)")[0][0])


class NX:
    """In memory only; 'disk' is a pickle of the whole graph, no transactions."""

    def __init__(self, work, data_dir):
        import networkx
        self.nx = networkx
        os.makedirs(work)
        self.path = os.path.join(work, "g.pkl")

    def load(self, data):
        self.G = g = self.nx.MultiGraph()
        g.add_nodes_from((i, {"name": n, "type": t, "descr": d}) for i, n, t, d in data["nodes"])
        self.insert(data["edges"])

    def insert(self, edges):
        self.G.add_edges_from((a, b, e, {"doc": d, "type": t, "weight": w, "quote": q}) for a, b, e, d, t, w, q in edges)

    def checkpoint(self):
        with open(self.path, "wb") as f:
            pickle.dump(self.G, f, protocol=5)
            f.flush()
            os.fsync(f.fileno())

    def disk_bytes(self):
        return du(self.path)

    def two_hop(self, s):
        out = set(self.nx.single_source_shortest_path_length(self.G, s, cutoff=2))
        out.discard(s)
        return out

    def delete_doc(self, d):  # full edge scan, no doc index
        bad = [(a, b, k) for a, b, k, v in self.G.edges(keys=True, data="doc") if v == d]
        ends = {x for a, b, _ in bad for x in (a, b)}
        self.G.remove_edges_from(bad)
        self.G.remove_nodes_from([n for n in ends if self.G.degree(n) == 0])

    def counts(self):
        return (self.G.number_of_nodes(), self.G.number_of_edges())


class IG:
    """In memory only. Vertex ids are renumbered on deletion, so a name->index map is rebuilt."""

    def __init__(self, work, data_dir):
        import igraph
        self.ig = igraph
        os.makedirs(work)
        self.path = os.path.join(work, "g.pkl")

    def load(self, data):
        cols = list(zip(*data["nodes"]))
        e = list(zip(*data["edges"]))
        self.G = self.ig.Graph(n=N_NODES, edges=list(zip(e[0], e[1])),
                               vertex_attrs={"eid_": list(cols[0]), "name": list(cols[1]), "type": list(cols[2]), "descr": list(cols[3])},
                               edge_attrs={"eid": list(e[2]), "doc": list(e[3]), "type": list(e[4]), "weight": list(e[5]), "quote": list(e[6])})
        self._map()

    def _map(self):
        self.ext = self.G.vs["eid_"]
        self.idx = {x: i for i, x in enumerate(self.ext)}

    def insert(self, edges):
        e = list(zip(*edges))
        self.G.add_edges([(self.idx[a], self.idx[b]) for a, b in zip(e[0], e[1])],
                         attributes={"eid": list(e[2]), "doc": list(e[3]), "type": list(e[4]), "weight": list(e[5]), "quote": list(e[6])})

    checkpoint, disk_bytes = NX.checkpoint, NX.disk_bytes

    def two_hop(self, s):
        if s not in self.idx:
            return set()
        out = {self.ext[i] for i in self.G.neighborhood(self.idx[s], order=2)}
        out.discard(s)
        return out

    def delete_doc(self, d):
        bad = [i for i, x in enumerate(self.G.es["doc"]) if x == d]
        ends = {v for i in bad for v in self.G.es[i].tuple}
        self.G.delete_edges(bad)
        self.G.delete_vertices([v for v in ends if self.G.degree(v) == 0])
        self._map()

    def counts(self):
        return (self.G.vcount(), self.G.ecount())


STORES = {
    "kuzu": (lambda w, d: KuzuLike(w, d, "kuzu"), "kuzu"),
    "real_ladybug": (lambda w, d: KuzuLike(w, d, "real_ladybug"), "real_ladybug"),
    "ladybug": (lambda w, d: KuzuLike(w, d, "ladybug"), "ladybug"),
    "sqlite": (SQLite, None),
    "duckdb": (DuckDB, "duckdb"),
    "falkordblite": (FalkorLite, "falkordblite"),
    "networkx": (NX, "networkx"),
    "igraph": (IG, "igraph"),
}


def latency(fn, seeds):
    for s in seeds[:10]:
        fn(s)
    times, sets = [], []
    for s in seeds:
        dt, out = timed(lambda: fn(s))
        times.append(dt * 1000)
        sets.append(sorted(out))
    q = statistics.quantiles(times, n=100, method="inclusive")
    return {"p50_ms": q[49], "p95_ms": q[94], "mean_result_size": statistics.mean(map(len, sets)),
            "result_hash": hashlib.sha256(json.dumps(sets).encode()).hexdigest()[:16]}


def run_one(name, data_dir, work):
    with open(os.path.join(data_dir, "data.pkl"), "rb") as f:  # written by this script
        data = pickle.load(f)
    factory, dist = STORES[name]
    db = factory(work, data_dir)
    version = md.version(dist) if dist else sqlite3.sqlite_version
    gc.collect()
    res = {"version": version}
    res["load_s"] = timed(lambda: (db.load(data), db.checkpoint()))[0]
    res["disk_mb"] = db.disk_bytes() / 1e6
    assert db.counts() == (N_NODES, N_EDGES), db.counts()
    res["two_hop"] = latency(db.two_hop, data["seeds"])
    if hasattr(db, "two_hop_alt"):
        res["two_hop_alt"] = latency(db.two_hop_alt, data["seeds"])
    res["insert_1000_edges_ms"] = timed(lambda: db.insert(data["extra"]))[0] * 1000
    assert db.counts() == (N_NODES, N_EDGES + N_INCR), db.counts()
    dels = [timed(lambda: db.delete_doc(d))[0] * 1000 for d in data["del_docs"]]
    res["delete_doc_ms_median"] = statistics.median(dels)
    res["counts_after_delete"] = db.counts()
    res["peak_rss_mb_process"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print("@@" + json.dumps(res))


def main():
    tmp = tempfile.mkdtemp(prefix="gsbench-")
    data = make_data()
    with open(f"{tmp}/data.pkl", "wb") as f:
        pickle.dump(data, f)
    for key, fn in (("nodes", "nodes.csv"), ("edges", "edges.csv")):
        with open(f"{tmp}/{fn}", "w", newline="") as f:
            csv.writer(f).writerows(data[key])
    out = {"config": dict(nodes=N_NODES, edges=N_EDGES, docs=N_DOCS, seeds=N_SEEDS, incremental_edges=N_INCR,
                          docs_deleted=N_DEL, repeats=REPEATS, rng_seed=SEED),
           "env": dict(python=platform.python_version(), platform=platform.platform(), cpus=os.cpu_count()),
           "runs": {}}
    for rep in range(REPEATS):  # interleaved so drift affects every store alike
        for name in STORES:
            work = f"{tmp}/{name}-{rep}"
            try:
                p = subprocess.run([sys.executable, os.path.abspath(__file__), "--one", name, tmp, work],
                                   capture_output=True, text=True, timeout=600)
                line = [l for l in p.stdout.splitlines() if l.startswith("@@")]
                r = json.loads(line[-1][2:]) if line else {"error": (p.stderr or p.stdout)[-1500:], "returncode": p.returncode}
            except subprocess.TimeoutExpired:
                r = {"error": "timeout 600s"}
            out["runs"].setdefault(name, []).append(r)
            print(rep, name, json.dumps(r)[:700], flush=True)
            shutil.rmtree(work, ignore_errors=True)
    summary = {}
    for name, runs in out["runs"].items():
        ok = [r for r in runs if "error" not in r]
        if not ok:
            continue
        med = lambda f: round(statistics.median(f(r) for r in ok), 3)
        s = {"version": ok[0]["version"], "ok_runs": len(ok),
             **{k: med(lambda r: r[k]) for k in ("load_s", "disk_mb", "insert_1000_edges_ms", "delete_doc_ms_median", "peak_rss_mb_process")},
             "two_hop_p50_ms": med(lambda r: r["two_hop"]["p50_ms"]), "two_hop_p95_ms": med(lambda r: r["two_hop"]["p95_ms"]),
             "result_hash": ok[0]["two_hop"]["result_hash"], "mean_result_size": ok[0]["two_hop"]["mean_result_size"],
             "counts_after_delete": ok[0]["counts_after_delete"]}
        if "two_hop_alt" in ok[0]:
            s.update(alt_p50_ms=med(lambda r: r["two_hop_alt"]["p50_ms"]), alt_p95_ms=med(lambda r: r["two_hop_alt"]["p95_ms"]),
                     alt_result_hash=ok[0]["two_hop_alt"]["result_hash"])
        summary[name] = s
    out["summary"] = summary
    with open(os.path.splitext(os.path.abspath(__file__))[0] + ".json", "w") as f:
        json.dump(out, f, indent=1)
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--one"]:
        run_one(*sys.argv[2:5])
    else:
        main()
