"""Pydantic models for the internal ML-1 contract.

The contract follows docs/total.md, section 11: ``POST /ml/skills/extract``
returns skill names with importance and the model/prompt version.

The ML layer never returns user identifiers: the backend binds results to a
user or a project.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExtractionSource = Literal["resume", "profile", "project"]


class SkillCandidate(BaseModel):
    """A skill found in the text, normalized later by the dictionary matcher."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    importance: float = Field(ge=0.0, le=1.0)


class ExtractSkillsRequest(BaseModel):
    """Text to analyze and the entity it belongs to."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    source: ExtractionSource


class ExtractSkillsResponse(BaseModel):
    """Skills extracted by ML-1 and the model/prompt version that produced them."""

    model_config = ConfigDict(extra="forbid")

    skills: list[SkillCandidate]
    model_version: str = Field(min_length=1)
