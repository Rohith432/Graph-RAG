"""What happens to a question before the search, and the choice of a sentence by the local answer model."""

from pathlib import Path

import pytest
from graphrag.app import build
from graphrag.config import Settings
from graphrag.generation.judge import FILES
from graphrag.models import Principal
from graphrag.understanding import Understander, faithful, invented
from graphrag.understanding.phrasing import full_question, unwrapped
from graphrag.understanding.steps import first_step
from question_fresh import DOCS, QUESTIONS
from test_generation import FakeLLM

ROOT = Path(__file__).resolve().parents[2]
ANYONE = Principal(name="u", groups=frozenset({"default"}))
CANE = """# Growing sugarcane

Sugarcane is planted from January to March in the south. The crop is ready 10 to 12 months after planting. Cutting begins when the
juice reaches a Brix reading of 18, usually between December and March.

The crop needs 1,500 to 2,500 mm of water. Stop irrigation 15 days before cutting.
"""
needs_models = pytest.mark.skipif(
    not all((ROOT / "models" / "reranker" / f).exists() for f in FILES) or not (ROOT / "models" / "minilm").exists(),
    reason="models not fetched",
)


def services(folder, docs, **settings):
    made = build(Settings(_env_file=None, data_dir=folder / "data", model_dir=ROOT / "models", **settings))
    for name, (text, group) in docs.items():
        (folder / name).write_text(text)
        assert made.pipeline.ingest_path(folder / name, access_group=group).status == "done"
    return made


@pytest.fixture(scope="module")
def farm(tmp_path_factory):
    docs = {
        "cane.md": (CANE, "default"),
        "rice.md": ("# Growing rice\n\nRice is harvested in October, when the grains have turned yellow.\n", "default"),
        "secret.md": ("The quellbar vines are pruned by Otto Brandsma.\n", "board"),
    }
    return services(tmp_path_factory.mktemp("farm"), docs, embedder="hashing")


def ask(made, question, who=ANYONE):
    return made.chat.ask(question, who, None, "auto", None, False)


# ---------- spelling ----------
@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("when to Harvet suger cane", "When should you harvest sugarcane?"),
        ("WHEN TO HARVET SUGER CANE", "When should you harvest sugarcane?"),
        ("When To Harvest Sugarcane", "When should you harvest sugarcane?"),
        ("let's say when to harvest sugar cane", "When should you harvest sugarcane?"),
        ("can u plz tell me wen shud i cut the cane", "When should i cut the cane?"),
        ("Who leads McArdle Ltd?", "Who leads McArdle Ltd?"),
        ("Who runs Tessera Tidal?", "Who runs Tessera Tidal?"),
        ('what does "suger cane" mean?', 'What does "suger cane" mean?'),
    ],
)
def test_what_a_question_is_read_as(farm, typed, read):
    understander = farm.pipeline.understander
    assert understander.plain(typed, ANYONE).question == read
    assert understander.plain(read, ANYONE).question == read  # once more changes nothing


def test_a_repair_never_shows_a_word_from_a_hidden_document(farm):
    typed = "who prunes the quelbar vines"
    assert "quellbar" not in farm.pipeline.understander.understand(typed, ANYONE).model_dump_json()
    board = Principal(name="b", groups=frozenset({"board"}))
    assert "quellbar" in farm.pipeline.understander.plain(typed, board).question


def test_understanding_can_be_switched_off(tmp_path):
    made = services(tmp_path, {"cane.md": (CANE, "default")}, embedder="hashing", understand=False)
    response = ask(made, "when to Harvet suger cane")
    assert response.understanding.question == "when to Harvet suger cane" and not response.understanding.alternatives


def test_a_command_is_stored_as_it_was_typed(farm):
    who = Principal(name="typist", groups=frozenset({"default"}))
    conversation = farm.conversations.create(who)
    farm.chat.ask("remember that my crop is suger cane", who, conversation.id)
    assert "suger cane" in farm.conversations.facts(who)[0].text


def test_the_typed_question_is_kept(farm):
    who = Principal(name="keeper", groups=frozenset({"default"}))
    conversation = farm.conversations.create(who)
    response = farm.chat.ask("when to Harvet suger cane", who, conversation.id)
    assert response.turn.rewrite.original == "when to Harvet suger cane" and response.turn.rewrite.method == "rules"
    assert response.understanding.corrections == [("Harvet", "harvest"), ("suger cane", "sugarcane")]


def test_a_verb_with_a_capital_is_no_name_even_if_no_document_has_it(tmp_path):
    """Found by hand on the page: here the only document says "cutting", never "harvest"."""
    made = services(tmp_path, {"cane.md": (CANE, "default")}, embedder="hashing")
    understand = made.pipeline.understander.understand("when to Harvet suger cane", ANYONE)
    assert understand.question == "When should you harvest sugarcane?" and any("cutting" in a for a in understand.alternatives)
    assert made.pipeline.understander.plain("Who works with Brandtt?", ANYONE).question == "Who works with Brandtt?"


# ---------- wording ----------
@pytest.mark.parametrize(
    ("typed", "asked"),
    [
        ("ok so can you tell me how to fix a tap please", "How do you fix a tap?"),
        ("best time to sow peas", "What is the best time to sow peas?"),
        ("I want to bake a loaf, how hot does the oven need to be??", "How hot does the oven need to be?"),
        (
            "I want to harvest rice, when should I do it?",
            "I want to harvest rice, when should I do it?",
        ),  # "it" needs the first part
        ("tell me about Helios", "tell me about Helios"),
        ("Hello", "Hello"),
    ],
)
def test_wrapping_words_go_and_short_forms_are_filled_in(typed, asked):
    assert full_question(unwrapped(typed)) == asked


@pytest.mark.parametrize(
    ("question", "first"),
    [
        ("Who leads the company that makes Kelpie?", "Which company makes Kelpie?"),
        ("Where is the firm that built the dam based?", "Which firm built the dam?"),
        ("Who is the brother of the keeper of the Rope Museum?", "Who is the keeper of the Rope Museum?"),
        ("Who leads Kelpie?", None),
        ("Who led the company that made Kelpie before 2014?", None),  # the parts would be answered for today
    ],
)
def test_a_question_is_taken_apart(question, first):
    step = first_step(question)
    assert (step and step.first) == first


@needs_models
def test_two_steps_are_both_shown(tmp_path):
    docs = {
        "a.txt": ("Kelpie is made by Fennimore Labs.", "default"),
        "b.txt": ("The head of Fennimore Labs is Sofia Hart.", "default"),
        "c.txt": ("The head of Birch Mills is Otto Lind.", "default"),
    }
    response = ask(services(tmp_path, docs), "Who is the head of the company that makes Kelpie?")
    shown = {c.chunk.id: c.chunk.text for c in response.retrieval.chunks}
    assert "Sofia Hart" in response.answer.text and "Otto Lind" not in response.answer.text
    assert all(c.quote in shown.get(c.chunk_id, c.quote) for c in response.answer.citations)


# ---------- with a model ----------
def understander(farm, *replies):
    return Understander(farm.settings, farm.db, farm.cache, FakeLLM(*replies))


def reply(question, alternatives=(), parts=()):
    return {"question": question, "alternatives": list(alternatives), "parts": list(parts)}


def test_a_model_may_rephrase_but_not_change_the_question(farm):
    good = understander(farm, reply("When is rice ready to be harvested?", ["rice cutting season"])).understand(
        "when to harvest rice", ANYONE, False
    )
    assert good.method == "llm" and good.question == "When is rice ready to be harvested?"
    assert "rice cutting season" in good.alternatives and "When should you harvest rice?" in good.alternatives
    other = understander(
        farm, reply("When is rice harvested in Punjab in 2024?", ["rice cutting in Punjab"], ["Who is Ann Lee?"])
    )
    kept = other.understand("when to harvest rice", ANYONE, False)
    assert kept.question == "When should you harvest rice?" and not any("Punjab" in a or "Ann" in a for a in kept.alternatives)


def test_a_failing_model_leaves_the_rules(farm):
    found = understander(farm).understand("when to Harvet suger cane", ANYONE, False)  # no reply left: the call raises
    assert found.method == "rules" and found.question == "When should you harvest sugarcane?"


@pytest.mark.parametrize(
    ("question", "other", "ok"),
    [
        ("Who led Acme in 2021?", "Who was the leader of Acme in 2021?", True),
        ("Who led Acme in 2021?", "Who was the leader of Acme?", False),
        ("Which pumps are not safe?", "Which pumps are safe?", False),
        ("Who led Acme?", "Who led Apex?", False),
        ("Who led Acme?", "", False),
    ],
)
def test_faithful(question, other, ok):
    assert faithful(question, other) is ok


def test_invented():
    assert invented("when to harvest rice", "rice harvest in Punjab") and not invented(
        "when to harvest rice", "rice cutting season"
    )


# ---------- the answer model ----------
@needs_models
@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("when to Harvet suger cane", "between December and March"),
        ("best time to cut sugarcane", "between December and March"),
        ("how much water does suger cane need", "2,500 mm"),
        ("wen do i stop watering the cane", "15 days before"),
        ("when to harvest rice", "October"),
        ("when to harvest wheat", None),
    ],
)
def test_the_sugarcane_questions(tmp_path_factory, question, answer):
    made = _real_farm(tmp_path_factory)
    response = ask(made, question)
    assert response.answer.abstained if answer is None else answer in response.answer.text


_made = {}


def _real_farm(factory):
    if "farm" not in _made:
        rice = "# Growing rice\n\nRice is harvested in October, when the grains have turned yellow.\n"
        _made["farm"] = services(factory.mktemp("real"), {"cane.md": (CANE, "default"), "rice.md": (rice, "default")})
    return _made["farm"]


@needs_models
def test_everyday_questions(tmp_path):
    """Practice questions, so the numbers flatter: 28 of 34 right when written down, none wrong, all 8 traps declined."""
    made = services(tmp_path, {n: (t, "default") for n, t in DOCS.items()})
    right = wrong = 0
    for question, wanted in QUESTIONS:
        answer = ask(made, question).answer
        if answer.abstained:
            continue
        if wanted and any(w.lower() in answer.text.lower() for w in wanted.split("|")):
            right += 1
        else:
            wrong += 1
    assert right >= 26 and wrong <= 1


def test_without_the_model_files_the_rules_answer_alone(tmp_path):
    from graphrag.generation.judge import make_judge

    assert make_judge(Settings(_env_file=None, model_dir=tmp_path)) is None
    (tmp_path / "reranker").mkdir()
    for name in FILES:
        (tmp_path / "reranker" / name).write_bytes(b"changed")
    assert make_judge(Settings(_env_file=None, model_dir=tmp_path)) is None  # a file that is not the pinned one is never loaded
