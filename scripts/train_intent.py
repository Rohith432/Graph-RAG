"""Train and cross-validate the local intent model. Run from the repo root: .venv/bin/python scripts/train_intent.py [--compare]

Needs NumPy, SciPy and the MiniLM files (scripts/fetch_models.py). Folds never split a paraphrase family. The penalty and all thresholds are chosen in inner folds, so the outer
scores are not tuned on their own test messages. The rules were written with the training file in view: scores that include rules are
optimistic, and only a separately written test set can correct that.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.optimize import minimize

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from graphrag.conversation import intent as rt  # noqa: E402

DATA = rt.MODEL_PATH.parent / "intent_training.txt"
REPORT = rt.MODEL_PATH.parent / "intent_cv.json"
PENALTIES = (0.01, 0.03, 0.1)
MAX_WRONG_GATE = 0.01  # share of real questions that may lose their search
DECIMALS = 2
NO_MODEL = {"gate": 2.0, "route": 2.0, "needs_history": 2.0, "needs_history_first_turn": 2.0, "ask_llm": 0.0}


@dataclass(frozen=True)
class Example:
    text: str
    family: str
    gate: str
    route: str
    flags: frozenset[str]


def load() -> list[Example]:
    rows, head = [], None
    for line in DATA.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            family, gate, route, flags = (part.strip() for part in line[3:].split("|"))
            head = (family, gate, route, frozenset(flags.split()))
            if gate not in rt.GATES or (gate == "question") != (route in rt.ROUTES) or head[3] - set(rt.FLAGS):
                raise ValueError(f"bad labels in family {family}")
        elif line and not line.startswith("//"):
            rows.append(Example(line, *head))
    texts = Counter(x.text.casefold() for x in rows)
    if repeated := [t for t, n in texts.items() if n > 1]:
        raise ValueError(f"repeated messages: {repeated}")
    return rows


def split(rows: list[Example], k: int, seed: int) -> np.ndarray:
    """Fold per message: whole families, spread evenly over the label combinations."""
    strata = defaultdict(list)
    for x in {x.family: x for x in rows}.values():
        strata[x.gate, x.route].append(x.family)
    rng, fold, n = np.random.default_rng(seed), {}, 0
    for key in sorted(strata):
        for family in rng.permutation(sorted(strata[key])):
            fold[str(family)] = n % k
            n += 1
    return np.array([fold[x.family] for x in rows])


def fit_linear(x, y: np.ndarray, classes: int, penalty: float) -> tuple[np.ndarray, np.ndarray]:
    """Softmax regression with an L2 penalty. Square-root class weights keep small classes alive without flooding the large one."""
    n, d = x.shape
    counts = np.bincount(y, minlength=classes)
    weight = np.sqrt(n / np.maximum(counts, 1))[y]
    weight /= weight.sum()
    target = np.eye(classes)[y]

    def loss(flat):
        w, b = flat[: d * classes].reshape(d, classes), flat[d * classes :]
        z = x @ w + b
        z = z - z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        gap = (p - target) * weight[:, None]
        value = -(weight * np.log(np.maximum((p * target).sum(axis=1), 1e-300))).sum() + penalty / n * (w * w).sum()
        return value, np.concatenate([(np.asarray(x.T @ gap) + 2 * penalty / n * w).ravel(), gap.sum(axis=0)])

    flat = minimize(loss, np.zeros((d + 1) * classes), jac=True, method="L-BFGS-B", options={"maxiter": 200}).x
    return flat[: d * classes].reshape(d, classes), flat[d * classes :]


def heads(x, rows: list[Example], penalty: float) -> tuple[np.ndarray, np.ndarray]:
    """Gate on all messages, route and flags on questions only."""
    asks = np.array([r.gate == "question" for r in rows])
    questions = [r for r in rows if r.gate == "question"]
    w, b = fit_linear(x, np.array([rt.GATES.index(r.gate) for r in rows]), len(rt.GATES), penalty)
    weights, bias = [w], [b]
    w, b = fit_linear(x[asks], np.array([rt.ROUTES.index(r.route) for r in questions]), len(rt.ROUTES), penalty)
    weights.append(w)
    bias.append(b)
    for flag in rt.FLAGS:
        w, b = fit_linear(x[asks], np.array([int(flag in r.flags) for r in questions]), 2, penalty)
        weights.append(w[:, 1:] - w[:, :1])
        bias.append(b[1:] - b[:1])
    return np.hstack(weights), np.concatenate(bias)


def body(text: str) -> str:
    return rt.strip_opener(rt.clean(text))


class Tfidf:
    """`kinds`: w = words, b = word pairs, c = characters."""

    def __init__(self, kinds: str):
        self.name, self.kinds = f"tfidf-{kinds}", kinds

    def fit(self, rows: list[Example], penalty: float) -> rt.LinearModel:
        found = [[f for f in rt.features(body(r.text)) if f[0] in self.kinds] for r in rows]
        families = defaultdict(set)
        for names, r in zip(found, rows, strict=True):
            for name in names:
                families[name].add(r.family)
        vocabulary = sorted(name for name, seen in families.items() if len(seen) >= 2)  # one family's wording does not generalise
        index = {name: i for i, name in enumerate(vocabulary)}
        df = Counter(name for names in found for name in names if name in index)
        idf = np.round([np.log((1 + len(rows)) / (1 + df[name])) + 1 for name in vocabulary], DECIMALS)
        at = [(i, index[name]) for i, names in enumerate(found) for name in names if name in index]
        i, j = np.array(at).T
        x = sparse.csr_matrix((idf[j], (i, j)), shape=(len(rows), len(vocabulary)))
        norm = np.sqrt(np.asarray(x.multiply(x).sum(axis=1)).ravel())
        x = sparse.csr_matrix(sparse.diags(1 / np.maximum(norm, 1e-12)) @ x)
        w, b = heads(x, rows, penalty)
        return rt.LinearModel(
            {
                "outputs": [*rt.GATES, *rt.ROUTES, *rt.FLAGS],
                "vocabulary": vocabulary,
                "idf": idf.tolist(),
                "weights": np.round(w.T, DECIMALS).tolist(),
                "bias": np.round(b, DECIMALS).tolist(),
                "thresholds": {},
            }
        )


class Dense:
    """MiniLM vectors with the same linear heads."""

    name = "minilm"

    def __init__(self, vectors: dict[str, np.ndarray]):
        self.vectors = vectors

    def fit(self, rows: list[Example], penalty: float) -> _DenseModel:
        x = np.stack([self.vectors[body(r.text)] for r in rows]).astype(np.float64)
        return _DenseModel(self.vectors, *heads(x, rows, penalty / 10))


class _DenseModel:
    def __init__(self, vectors, w, b):
        self.vectors, self.w, self.b, self.thresholds = vectors, np.round(w, DECIMALS), np.round(b, DECIMALS), {}

    def scores(self, text: str):
        z = self.vectors[text] @ self.w + self.b
        g, r = len(rt.GATES), len(rt.GATES) + len(rt.ROUTES)
        return rt._softmax(z[:g]), rt._softmax(z[g:r]), 1 / (1 + np.exp(-z[r:]))


class Both:
    """What the application uses: the mean of the two logits."""

    name = "tfidf+minilm"

    def __init__(self, sparse_kind: Tfidf, dense: Dense):
        self.sparse_kind, self.dense = sparse_kind, dense

    def fit(self, rows: list[Example], penalty: float) -> rt.LinearModel:
        words, dense = self.sparse_kind.fit(rows, penalty), self.dense.fit(rows, penalty)
        data = {
            "outputs": [*rt.GATES, *rt.ROUTES, *rt.FLAGS],
            "vocabulary": list(words.index),
            "idf": words.idf.tolist(),
            "weights": words.weights.T.tolist(),
            "bias": words.bias.tolist(),
            "thresholds": {},
            "dense": {"weights": dense.w.T.tolist(), "bias": dense.b.tolist(), "thresholds": {}},
        }
        return rt.LinearModel(data, self.dense.vectors.__getitem__)


def f1(gold: list, got: list, label) -> float:
    tp = sum(a == b == label for a, b in zip(gold, got, strict=True))
    wrong = sum((a == label) != (b == label) for a, b in zip(gold, got, strict=True))
    return 2 * tp / (2 * tp + wrong) if tp else 0.0


def macro(gold: list, got: list, labels) -> float:
    return float(np.mean([f1(gold, got, label) for label in labels]))


def thresholds(rows: list[Example], scores: list[tuple]) -> dict[str, float]:
    """Chosen on out-of-fold scores of the messages that the rules leave to the model."""
    grid = np.round(np.arange(0, 0.96, 0.05), 2)
    open_gate = [i for i, r in enumerate(rows) if rt.rule_gate(rt.clean(r.text)) is None]
    gold = [rows[i].gate for i in open_gate]
    tops = [rt.top(scores[i][0]) for i in open_gate]
    asks = max(1, sum(g == "question" for g in gold))
    gate_t = float(grid[-1])
    for t in grid:
        got = [rt.GATES[g] if m >= t else "question" for g, _, m in tops]
        if sum(a == "question" != b for a, b in zip(gold, got, strict=True)) / asks <= MAX_WRONG_GATE:
            gate_t = float(t)
            break

    free = [i for i in open_gate if rows[i].gate == "question" and rt.rule_route(body(rows[i].text)) is None]
    gold = [rows[i].route for i in free]
    tops_r = [rt.top(scores[i][1]) for i in free]
    route_t = max(grid, key=lambda t: (macro(gold, [rt.ROUTES[r] if m >= t else "lookup" for r, _, m in tops_r], rt.ROUTES), t))
    asked = [i for i in open_gate if rows[i].gate == "question"]
    gold = ["needs_history" in rows[i].flags for i in asked]
    p = [scores[i][2][0] for i in asked]
    history_t = max(grid[2:], key=lambda t: f1(gold, [x >= t for x in p], True))

    def precision(t: float) -> float:
        chosen = [g for g, x in zip(gold, p, strict=True) if x >= t]
        return sum(chosen) / len(chosen) if chosen else 1.0

    first_t = next((t for t in grid if t >= history_t and precision(t) >= 0.97), grid[-1])

    # Ask an LLM where the local decision is right at most 60% of the time.
    settled = []
    for i in open_gate:
        if rows[i].gate == "question" and rt.rule_route(body(rows[i].text)):
            continue
        g, _, gm = rt.top(scores[i][0])
        r, _, rm = rt.top(scores[i][1])
        question = rt.GATES[g] == "question"
        settled.append(
            (min(gm, rm) if question else gm, rt.GATES[g] == rows[i].gate and (not question or rt.ROUTES[r] == rows[i].route))
        )
    ask_t = max(t for t in grid if np.mean([ok for m, ok in settled if m < t] or [False]) <= 0.6)
    return {
        "gate": gate_t,
        "route": float(route_t),
        "needs_history": float(history_t),
        "needs_history_first_turn": float(first_t),
        "ask_llm": float(ask_t),
    }


def tune(kind, rows: list[Example], seed: int) -> tuple[float, dict[str, float]]:
    fold = split(rows, 4, seed)
    best = None
    for penalty in PENALTIES:
        scores: list = [None] * len(rows)
        for k in range(4):
            model = kind.fit([r for r, f in zip(rows, fold, strict=True) if f != k], penalty)
            for i in np.flatnonzero(fold == k):
                scores[i] = model.scores(body(rows[i].text))
        asks = [i for i, r in enumerate(rows) if r.gate == "question"]
        quality = macro([r.gate for r in rows], [rt.GATES[rt.top(s[0])[0]] for s in scores], rt.GATES) + macro(
            [rows[i].route for i in asks], [rt.ROUTES[rt.top(scores[i][1])[0]] for i in asks], rt.ROUTES
        )
        if best is None or quality > best[0]:
            best = (quality, penalty, thresholds(rows, scores))
    return best[1], best[2]


def run_cascade(model, rows: list[Example]) -> list[tuple[str, str, set[str]]]:
    classifier = rt.CascadeIntentClassifier(None, model=model)
    out = []
    for r in rows:
        x = classifier.classify(r.text, has_history=True)
        out.append((x.gate, x.route, {f for f in rt.FLAGS if getattr(x, f)}))
    return out


def run_model(model, rows: list[Example]) -> list[tuple[str, str, set[str]]]:
    out = []
    for r in rows:
        g, route, flags = model.scores(body(r.text))
        out.append(
            (rt.GATES[rt.top(g)[0]], rt.ROUTES[rt.top(route)[0]], {f for f, p in zip(rt.FLAGS, flags, strict=True) if p >= 0.5})
        )
    return out


def measure(rows: list[Example], got: list[tuple[str, str, set[str]]]) -> dict:
    """Route and flags are scored on true questions, whatever gate was chosen."""
    gold = [r.gate for r in rows]
    gates = [g for g, _, _ in got]
    asks = [i for i, r in enumerate(rows) if r.gate == "question"]
    routes, routed = [rows[i].route for i in asks], [got[i][1] if got[i][0] == "question" else "none" for i in asks]
    wrong_gate = sum(gates[i] != "question" for i in asks)
    out = {
        "gate_macro_f1": macro(gold, gates, rt.GATES),
        "gate_f1": {g: f1(gold, gates, g) for g in rt.GATES},
        "questions_gated_away": wrong_gate / len(asks),
        "route_macro_f1": macro(routes, routed, rt.ROUTES),
        "route_f1": {r: f1(routes, routed, r) for r in rt.ROUTES},
        "flag_f1": {f: f1([f in rows[i].flags for i in asks], [f in got[i][2] for i in asks], True) for f in rt.FLAGS},
    }
    return json.loads(json.dumps(out), parse_float=lambda x: round(float(x), 3))


def cross_validate(kinds: list, rows: list[Example], seeds: tuple[int, ...]) -> dict:
    results: dict[str, list] = defaultdict(list)
    errors: Counter = Counter()
    for seed in seeds:
        fold = split(rows, 5, seed)
        for kind in kinds:
            alone, cascade = [None] * len(rows), [None] * len(rows)
            for k in range(5):
                train = [r for r, f in zip(rows, fold, strict=True) if f != k]
                test = np.flatnonzero(fold == k)
                penalty, limits = tune(kind, train, seed + 100)
                model = kind.fit(train, penalty)
                model.thresholds = limits
                for target, run in ((alone, run_model), (cascade, run_cascade)):
                    for i, result in zip(test, run(model, [rows[i] for i in test]), strict=True):
                        target[i] = result
            results[f"{kind.name} alone"].append(measure(rows, alone))
            results[f"rules + {kind.name}"].append(measure(rows, cascade))
            if kind is kinds[0]:
                errors.update(
                    r.text
                    for r, c in zip(rows, cascade, strict=True)
                    if (c[0], c[1] if r.route != "-" else "-") != (r.gate, r.route)
                )
    return {"scores": {name: _mean(runs) for name, runs in results.items()}, "errors": errors}


def _mean(runs: list[dict]) -> dict:
    return {
        key: _mean([r[key] for r in runs]) if isinstance(value, dict) else round(float(np.mean([r[key] for r in runs])), 3)
        for key, value in runs[0].items()
    }


def minilm_vectors(rows: list[Example]) -> dict[str, np.ndarray]:
    embedder = rt.sentence_embedder(Path("models"))
    texts = sorted({body(r.text) for r in rows})
    return {text: embedder.embed([text])[0] for text in texts}  # one by one, as the application does it


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", action="store_true", help="also compare the separate feature groups (slower)")
    parser.add_argument("--errors", type=int, default=0, help="print this many cross-validation errors")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    rows = load()
    words, dense = Tfidf("wbc"), Dense(minilm_vectors(rows))
    both = Both(words, dense)
    kinds = [both, words, *([dense, Tfidf("wb"), Tfidf("c")] if args.compare else [])]
    scores, errors = {"majority": measure(rows, [("question", "lookup", set())] * len(rows))}, Counter()
    if args.repeats:
        result = cross_validate(kinds, rows, tuple(range(1, args.repeats + 1)))
        scores, errors = scores | result["scores"], result["errors"]
    empty = rt.LinearModel(
        {
            "outputs": [*rt.GATES, *rt.ROUTES, *rt.FLAGS], "vocabulary": ["w:?"], "idf": [1.0], "weights": [[0.0]] * (len(rt.GATES) + len(rt.ROUTES) + 3),
            "bias": [0.0] * (len(rt.GATES) + len(rt.ROUTES) + 3), "thresholds": NO_MODEL,
        }
    )  # fmt: skip
    scores["rules only (written with this data in view)"] = measure(rows, run_cascade(empty, rows))
    print(json.dumps(scores, indent=1))
    for text, n in errors.most_common(args.errors):
        print(n, text)

    penalty, limits = tune(words, rows, 7)
    model = words.fit(rows, penalty)
    dense_penalty, dense_limits = tune(both, rows, 7)
    vectors = dense.fit(rows, dense_penalty)
    data = {
        "outputs": [*rt.GATES, *rt.ROUTES, *rt.FLAGS],
        "penalty": penalty,
        "thresholds": limits,
        "vocabulary": list(model.index),
        "idf": model.idf.tolist(),
        "bias": model.bias.tolist(),
        "weights": model.weights.T.tolist(),
        "dense": {
            "penalty": dense_penalty, "thresholds": dense_limits, "bias": vectors.b.tolist(), "weights": vectors.w.T.tolist(),
        },
    }  # fmt: skip
    rt.MODEL_PATH.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if args.repeats >= 3 and not args.compare:
        summary = {
            "messages": len(rows),
            "families": len({r.family for r in rows}),
            "repeats": args.repeats,
            "outer_folds": 5,
            "scores": scores,
        }
        REPORT.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(len(rows), "messages,", len(model.index), "features,", rt.MODEL_PATH.stat().st_size, "bytes")
    print("words", penalty, limits, "\nboth", dense_penalty, dense_limits)


if __name__ == "__main__":
    main()
