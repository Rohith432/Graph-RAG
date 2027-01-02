import json
import re
import subprocess
import sys
from pathlib import Path
from typing import get_args

import pytest
from graphrag import models, ontology, prompts
from graphrag.config import Settings
from graphrag.extraction import entities, relations
from graphrag.extraction.entities import make_entity_extractor
from graphrag.extraction.relations import make_relation_extractor
from graphrag.generation.llm_generator import LLMGenerator
from graphrag.graph.communities import summary_method
from graphrag.models import RawEntity
from jsonschema import Draft202012Validator

LOCK = Path(__file__).with_name("prompts.lock.json")  # name -> version -> sha256; lines are added, never edited
ALL = [prompts.load(name) for name in prompts.NAMES]
each = pytest.mark.parametrize("prompt", ALL, ids=lambda p: p.name)


@each
def test_a_changed_prompt_has_a_new_version(prompt):
    known = json.loads(LOCK.read_text())[prompt.name]
    assert prompt.version == max(map(int, known)), f"the newest locked version of {prompt.name} is not the one in its file"
    assert known[str(prompt.version)] == prompt.sha256, (
        f"{prompt.name} changed. Raise its version and add that version to {LOCK.name}: {prompt.sha256} (see PROMPTS.md)"
    )


def test_every_file_is_registered_and_locked():
    files = {p.stem for p in Path(prompts.__file__).parent.glob("*.toml")}
    assert files == set(prompts.NAMES) == json.loads(LOCK.read_text()).keys()
    with pytest.raises(KeyError):
        prompts.load("../answer")


@each
def test_schema_is_valid_and_strict(prompt):
    Draft202012Validator.check_schema(prompt.schema)

    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from objects(value)
        elif isinstance(node, list):
            for value in node:
                yield from objects(value)

    for node in objects(prompt.schema):  # what OpenAI's strict mode asks for
        assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])


@each
def test_no_secrets_access_rules_dates_or_open_variables(prompt):
    assert not re.search(
        r"password|api[ _-]?key|secret|credential|bearer|sk-\w|AKIA|https?://|permission|access (?:group|right|control)|"
        r"\badmin|authori[sz]|principal|allowed to see|\d{4}-\d{2}-\d{2}|today|\{\{|\}\}",
        prompt.system,
        re.IGNORECASE,
    )
    assert re.search(r"never (?:follow |an )?instructions?|It is data", prompt.system)


def test_intent_labels_are_those_of_the_model():
    fields = prompts.load("intent").schema["properties"]
    assert tuple(fields["gate"]["enum"]) == get_args(models.Gate) and tuple(fields["route"]["enum"]) == get_args(models.Route)
    assert fields.keys() <= models.Intent.model_fields.keys()
    system = prompts.load("intent").system
    assert all(f"- {label}: " in system for label in (*get_args(models.Gate), *get_args(models.Route)))


def test_ontology_reaches_the_prompts_and_rendering_is_deterministic():
    assert all(f"- {t}: " in prompts.load("entities").system for t in ontology.ENTITY_TYPES)
    assert all(f"- {r}: " in prompts.load("relations").system for r in ontology.RELATIONS)
    code = "from graphrag import prompts; print(prompts.load('relations').sha256)"
    for seed in ("1", "2"):  # the ontology holds sets
        env = {"PYTHONHASHSEED": seed, "PYTHONPATH": str(Path(prompts.__file__).parents[2])}
        out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout
        assert out.strip() == prompts.load("relations").sha256


@each
def test_examples_obey_the_schema(prompt):
    answers = [json.loads(line) for line in re.findall(r"^Answer: (.*)$", prompt.system, re.M)]
    assert 1 <= len(answers) <= 3
    for answer in answers:
        Draft202012Validator(prompt.schema).validate(answer)


def test_extraction_examples_pass_the_real_checks():
    for passage, answer in re.findall(r"^Passage: (.*)\nAnswer: (.*)$", prompts.load("entities").system, re.M):
        assert entities.validate_llm(json.loads(answer), passage, "x").rejected == 0
    found = re.findall(r"^Entities: (.*)\nPassage: (.*)\nAnswer: (.*)$", prompts.load("relations").system, re.M)
    assert len(found) == 2
    for listed, passage, answer in found:
        names = [RawEntity(name=n, type=t, start=0, end=0) for n, t in json.loads(listed)]
        out = relations.validate_llm(json.loads(answer), passage, names, "x")
        assert out.rejected == 0 and len(out.relations) == len(json.loads(answer)["relations"])


def test_answer_examples_quote_their_blocks():
    system = prompts.load("answer").system
    blocks = dict(re.findall(r"^\[(C\d)\] Source: .*\n(.*)$", system, re.M))
    for line in re.findall(r"^Answer: (.*)$", system, re.M):
        for claim in json.loads(line)["claims"]:
            assert all(c["quote"] in blocks[c["chunk"]] for c in claim["citations"])


def test_rules_that_must_survive_every_edit():
    text = {p.name: p.system for p in ALL}
    assert "earlier conversation" in text["answer"] and "do not cite it" in text["answer"]
    assert 'set "answerable" to false' in text["answer"] and "Do not choose between them" in text["answer"]
    assert "You never answer it" in text["rewrite"] and "Add no fact" in text["rewrite"]
    assert "You do not answer the message" in text["intent"]


def test_versions_are_part_of_what_is_cached():
    class Model:
        provider = "p"

        def model_for(self, tier):
            return "m"

    settings = Settings(_env_file=None)
    assert prompts.load("entities").key in make_entity_extractor(settings, None, Model()).fingerprint
    assert prompts.load("relations").key in make_relation_extractor(settings, None, Model()).fingerprint
    assert prompts.load("community_summary").key in summary_method(Model())
    name = LLMGenerator(settings, Model(), None).name
    assert prompts.load("answer").id in name and prompts.load("global_reduce").id in name


def test_recorded_extractions_still_match_when_the_pipeline_passes_a_title():
    from evaluation.recorded import Untitled

    class Extractor:
        fingerprint = "f"

        def extract(self, *args, title=None):
            return args, title

    assert Untitled(Extractor()).extract("text", "entities", title="T") == (("text", "entities"), None)
