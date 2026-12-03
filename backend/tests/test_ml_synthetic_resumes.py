import json
from pathlib import Path

import pytest

from backend.ml.extraction import fallback_extract_skills
from backend.ml.masking import mask_pii
from backend.ml.normalization import default_dictionary
from backend.ml.openrouter import build_payload
from backend.ml.service import hash_text
from backend.repositories.llm_calls import LLMCallRecord

DATASET = Path(__file__).resolve().parents[2] / "data" / "ml" / "masking_examples.json"
PLACEHOLDERS = {
    "[PHONE]",
    "[EMAIL]",
    "[URL]",
    "[USERNAME]",
    "[NAME]",
    "[ADDRESS]",
    "[BIRTH_DATE]",
}


def load_examples() -> list[dict]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


EXAMPLES = load_examples()


def test_synthetic_dataset_has_valid_schema_and_reproducible_size():
    assert 20 <= len(EXAMPLES) <= 30
    assert len({example["id"] for example in EXAMPLES}) == len(EXAMPLES)
    assert {example["source"] for example in EXAMPLES} <= {
        "resume",
        "profile",
        "project",
    }
    for example in EXAMPLES:
        assert set(example) >= {
            "id",
            "source",
            "text",
            "expected_masked_text",
            "expected_skills",
            "pii",
            "placeholders",
        }
        assert example["id"].startswith("synth-resume-")
        assert example["text"]
        assert example["expected_skills"]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda example: example["id"])
def test_masking_matches_frozen_expectation(example):
    result = mask_pii(example["text"])

    assert result.text == example["expected_masked_text"]
    assert set(example["placeholders"]) <= PLACEHOLDERS
    assert set(example["placeholders"]) <= {
        placeholder for placeholder in PLACEHOLDERS if placeholder in result.text
    }
    for value in example["pii"]:
        assert value not in result.text


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda example: example["id"])
def test_outbound_payload_has_no_synthetic_pii_and_keeps_skills(example):
    payload = build_payload(example["text"], prompt="prompt")
    content = payload["messages"][1]["content"]

    for value in example["pii"]:
        assert value not in content
    assert any(placeholder in content for placeholder in example["placeholders"])

    detected = {skill.name for skill in fallback_extract_skills(content)}
    assert set(example["expected_skills"]) <= detected


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda example: example["id"])
def test_journal_metadata_contains_no_text_or_pii(example):
    record = LLMCallRecord(
        input_hash=hash_text(example["text"]),
        purpose="skill_extraction",
        model="test-model",
        status="success",
    )
    rendered = str(record)

    assert len(record.input_hash) == 64
    assert example["text"] not in rendered
    for value in example["pii"]:
        assert value not in rendered


def test_dataset_uses_only_reserved_test_contacts():
    for example in EXAMPLES:
        for value in example["pii"]:
            if "@" in value and "." in value:
                assert "@example.test" in value or "example.test" in value
            if "900" in value:
                assert "000" in value


def test_expected_skills_are_canonical():
    dictionary = default_dictionary()
    for example in EXAMPLES:
        for skill in example["expected_skills"]:
            assert dictionary.normalize(skill) == skill
