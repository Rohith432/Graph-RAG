"""Expected values are worked out by hand in the comments."""

import math

import pytest

from evaluation import metrics as m

approx = pytest.approx


def test_prf_and_micro():
    assert m.prf(2, 4, 8) == approx((0.5, 0.25, 1 / 3))  # 2*.5*.25/.75
    assert m.prf(0, 0, 0) == (0, 0, 0)
    # tp 1+2=3, predicted 2+4=6, gold 4+1=5
    assert m.micro([(1, 2, 4), (2, 4, 1)]) == approx((0.5, 0.6, 2 * 0.5 * 0.6 / 1.1))


def test_ignored_predictions_count_neither_way():
    # predicted a,b,c,d; gold a,e; b is optional; "a" stays scored although it is also listed as ignored
    assert m.set_counts({"a", "b", "c", "d"}, {"a", "e"}, ignore={"b", "a"}) == (1, 3, 2)


def test_resolve_exact_alias_and_partial():
    names = {1: ["Tessera Tidal", "HMS"], 2: ["Tessera Analytics"], 3: ["Paul Brandt"]}
    assert m.resolve("hms", names) == 1
    assert m.resolve("Brandt", names) is None
    assert m.resolve("Brandt", names, partial=True) == 3
    assert m.resolve("Tessera", names, partial=True) is None  # two candidates
    assert m.resolve("the company Tessera Tidal", names, partial=True) == 1


def test_contains_needs_whole_words():
    assert m.contains("It was led by\nOwen TARRANT.", "owen tarrant")
    assert not m.contains("Valerie", "Vale")
    assert not m.contains("anything", "")


def test_quote_in_table_rows_and_ocr():
    row = "| SpindleDB | Open Grid Foundation | 2017 |"
    assert m.quote_in(row, "Project: SpindleDB; Maintained by: Open Grid Foundation; First release: 2017")
    assert not m.quote_in(row, "Open Grid Foundation, 2017, SpindleDB")
    assert not m.quote_in("The Trust has not taken a share", "The Trust has n0t taken a share")
    assert m.quote_in("The Trust has not taken a share", "The Trust has n0t taken a share", ocr=True)
    assert not m.quote_in("The Trust has not taken a share", "", ocr=True)


def test_quote_in_csv_and_json():
    row = 'Array,Meridian,"Skerry Sound, north",24,,done'
    assert m.quote_in(row, "site: Array; operator: Meridian; location: Skerry Sound, north; units: 24; status: done")
    assert not m.quote_in(row, "site: Array; operator: Corvane; location: Skerry Sound, north; units: 24; status: done")
    fragment = '"name": "Kelpie",\n  "vendor": "Fennimore Labs",\n  "requires": ["SpindleDB"]'
    assert m.quote_in(fragment, "components name: Kelpie components vendor: Fennimore Labs components requires: SpindleDB")
    assert not m.quote_in(fragment, "name: Loomgrid vendor: Fennimore Labs requires: SpindleDB")
    assert not m.quote_in("one, two, three, four", "one x two x three x four")  # prose needs the exact words


def test_pairwise_and_b_cubed():
    gold = {1: "A", 2: "A", 3: "A", 4: "B", 5: "B"}
    predicted = {1: "x", 2: "x", 3: "y", 4: "y", 5: "y"}
    # predicted pairs 12,34,35,45 (4); gold pairs 12,13,23,45 (4); shared 12,45 (2)
    assert m.pairwise(predicted, gold) == approx((0.5, 0.5, 0.5))
    # precision: 1,1,1/3,2/3,2/3 -> 11/15; recall: 2/3,2/3,1/3,1,1 -> 11/15
    assert m.b_cubed(predicted, gold) == approx((11 / 15, 11 / 15, 11 / 15))
    assert m.b_cubed(gold, gold) == (1, 1, 1)


def test_duplicate_rate_and_provenance():
    assert m.duplicate_entity_rate({"e1": "TT", "e2": "TT", "e3": "PB", "e4": "TB"}) == 0.25  # one surplus of four
    items = [[("ab", "xaby")], [("ab", "xaby"), ("zz", "xaby")], [], [("", "x")]]
    assert m.provenance_coverage(items) == 0.25


def test_retrieval_metrics():
    ranking = [set(), {0}, {0}, {1, 2}, set()]  # three gold facts
    assert m.recall_at(ranking, 3, 3) == approx(1 / 3)
    assert m.recall_at(ranking, 3, 10) == 1
    assert m.precision_at(ranking, 5) == approx(3 / 5)
    assert m.precision_at(ranking, 10) == approx(3 / 10)  # k stays fixed when fewer are returned
    assert (m.hit_at(ranking, 1), m.hit_at(ranking, 2)) == (0, 1)
    assert m.reciprocal_rank(ranking, 10) == 0.5
    assert m.reciprocal_rank(ranking, 1) == 0
    assert (m.all_evidence_at(ranking, 3, 3), m.all_evidence_at(ranking, 3, 4)) == (0, 1)
    # gains 0,1,0 (repeat),2; ideal order {1,2},{0}: 2/log2(2) + 1/log2(3)
    expected = (1 / math.log2(3) + 2 / math.log2(5)) / (2 + 1 / math.log2(3))
    assert m.ndcg_at(ranking, [{0}, {0}, {1, 2}, set()], 5) == approx(expected)
    assert m.ndcg_at([{1, 2}, {0}], [{0}, {0}, {1, 2}], 5) == approx(1)
    assert m.ndcg_at([], [], 5) == 0


def test_facts_treat_same_number_as_alternatives():
    evidence = [
        {"fact": 0, "document": "d1", "quote": "Vale runs the group"},
        {"fact": 0, "document": "d2", "quote": "the boss is Vale"},
        {"fact": 1, "document": "d1", "quote": "It owns Quillon"},
    ]
    assert m.facts_in("d1", "Vale runs the group. It owns Quillon.", evidence) == {0, 1}
    assert m.facts_in("d2", "Everyone says the boss is Vale.", evidence) == {0}
    assert m.facts_in("d3", "Any text", [{"fact": 0, "document": "d3", "quote": None}]) == {0}  # passage-level gold
    assert m.facts_in("d3", "Vale runs the group.", evidence) == set()


def test_path_uses_best_path():
    gold = {"ab", "bc", "cd"}
    assert m.path_prf([{"ab"}, {"ab", "bc", "xx"}], gold) == approx((2 / 3, 2 / 3, 2 / 3))
    assert m.path_prf([], gold) == (0, 0, 0)


def test_abstention():
    # abstained on q1 (answerable), q3, q4 (not); answered q2 (answerable), q5 (not)
    scores = m.abstention([True, False, True, True, False], [True, True, False, False, False])
    assert scores == approx({"precision": 2 / 3, "recall": 2 / 3, "false_abstain_rate": 0.5})


def test_answer_scores():
    gold = [["Hana Lindqvist"], ["Davit Maro", "Maro"]]
    assert m.answer_containment("It was Maro [1].", gold) == 0.5
    assert m.answer_containment("Nobody has no stake", [["No", "not being bought"]]) == 0
    assert m.answer_containment("No, it is independent", [["No"]]) == 1
    assert m.answer_containment("In [2017] [1, 2]", [["1"]]) == 0  # markers are not answer words
    assert m.exact_match("The Open Grid Foundation [2]", [["OGF", "Open Grid Foundation"]]) == 1
    assert m.exact_match("Open Grid", [["OGF", "Open Grid Foundation"]]) == 0
    # answer words: it is open grid foundation (5); 3 shared; p .6, r 1
    assert m.token_f1("It is the Open Grid Foundation", [["OGF", "Open Grid Foundation"]]) == approx(0.75)


def test_citations():
    chunks = {"c1": "Vale runs the group from Ostmere.", "c2": "Rain."}
    assert m.citation_validity([("c1", "Vale runs"), ("c1", "Vale ran"), ("c9", "Rain.")], chunks) == approx(1 / 3)
    evidence = [
        {"fact": 0, "document": "d1", "quote": "Vale runs the group from Ostmere."},
        {"fact": 1, "document": "d2", "quote": "It owns a battery company."},
    ]
    # first is a 4-word part of the gold span, second is in the wrong document
    scores = m.citation_prf([("d1", "Vale runs the group"), ("d1", "It owns a battery company.")], evidence)
    assert scores == approx((0.5, 0.5, 0.5))


def test_bootstrap():
    same = m.paired_bootstrap([1, 1, 1], [0.5, 0.5, 0.5])
    assert same == approx({"difference": 0.5, "low": 0.5, "high": 0.5})
    spread = m.paired_bootstrap([1, 0, 1, 1] * 10, [0, 0, 1, 0] * 10)
    # differences 1,0,0,1: mean .5, sd .5, standard error .5/sqrt(40)=.079, so roughly .5 +- .155
    assert spread["low"] == approx(0.345, abs=0.03) and spread["high"] == approx(0.655, abs=0.03)
    with pytest.raises(ValueError):
        m.paired_bootstrap([], [])


def test_randomisation():
    # five differences of +1: only all-plus and all-minus reach |5|, so 2/32
    assert m.paired_randomisation([1] * 5, [0] * 5) == approx(2 / 32)
    assert m.paired_randomisation([1, 0], [1, 0]) == 1
    # +1,+1,-1: sums are 3,1,1,1,-1,-1,-1,-3, all at least |1|
    assert m.paired_randomisation([1, 1, 0], [0, 0, 1]) == 1
    assert m.paired_randomisation([1] * 30, [0] * 30) == approx(1 / 10_001)


def test_holm():
    # sorted .01*3=.03, .03*2=.06, .04*1=.04 raised to .06
    assert m.holm({"a": 0.04, "b": 0.01, "c": 0.03}) == approx({"b": 0.03, "c": 0.06, "a": 0.06})
