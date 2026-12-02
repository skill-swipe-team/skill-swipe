import json
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "ml" / "prompts"


def test_prompt_versions_are_numbered():
    assert (PROMPTS_DIR / "skill_extraction.v1.md").is_file()
    assert (PROMPTS_DIR / "skill_extraction.v2.md").is_file()


def test_v2_prompt_and_schema_describe_same_payload():
    prompt = (PROMPTS_DIR / "skill_extraction.v2.md").read_text(encoding="utf-8")
    schema = json.loads(
        (PROMPTS_DIR / "skill_extraction.schema.json").read_text(encoding="utf-8")
    )

    assert '"importance"' in prompt
    assert '"skills"' in prompt

    assert schema["additionalProperties"] is False
    assert schema["required"] == ["skills"]

    skill_item = schema["properties"]["skills"]["items"]
    assert set(skill_item["required"]) == {"name", "importance"}
    assert skill_item["additionalProperties"] is False
    assert skill_item["properties"]["importance"]["minimum"] == 0
    assert skill_item["properties"]["importance"]["maximum"] == 1
    assert skill_item["properties"]["name"]["minLength"] == 1
