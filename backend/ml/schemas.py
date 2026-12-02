"""Pydantic models for the internal ML contracts.

The contracts follow docs/total.md, section 11:

- ML-1: ``POST /ml/skills/extract`` returns skill names with importance.
- ML-2: ``POST /ml/rank`` returns candidate scores for one subject.

The ML layer never returns user identifiers: the backend binds results to a
user or a project.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExtractionSource = Literal["resume", "profile", "project"]
RankSubjectType = Literal["expert", "project"]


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

    skills: list[SkillCandidate] = Field(default_factory=list)
    model_version: str = Field(min_length=1)


class RankSubject(BaseModel):
    """The subject whose feed is ranked: an expert profile or a project."""

    model_config = ConfigDict(extra="forbid")

    type: RankSubjectType
    id: int = Field(gt=0)


class RankRequest(BaseModel):
    """Candidates to score for one subject."""

    model_config = ConfigDict(extra="forbid")

    subject: RankSubject
    candidate_ids: list[int] = Field(min_length=1)


class RankedCandidate(BaseModel):
    """One ranked candidate; scores are comparable within a single response."""

    model_config = ConfigDict(extra="forbid")

    id: int = Field(gt=0)
    score: float = Field(ge=0.0, le=1.0)


class RankResponse(BaseModel):
    """Ranking produced by ML-2 and the model version that produced it."""

    model_config = ConfigDict(extra="forbid")

    ranking: list[RankedCandidate] = Field(default_factory=list)
    model_version: str = Field(min_length=1)
