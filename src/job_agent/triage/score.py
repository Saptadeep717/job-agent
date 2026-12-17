"""The /hunt scoring contract: what Claude Code must produce for each job (validated here).

Rubric (sum 100):
    stack       0-20  required stacks you have / required stacks listed x 20
    must_haves  0-30  other required skills you have / total x 30
    experience  0-20  min years required: 0-1 -> 20, 2 -> 16, 3 -> 10, not stated -> 15
    role        0-20  from the profile's `triage.role_fit` table (kind of role -> points)
    location    0-10  target city or remote in the target country 10, else 0
A hard blocker (e.g. the only required language is one you don't have) caps the score at 49.
Scores rank jobs; they never remove them.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from job_agent.models import MatchLevel
from job_agent.profile import Triage

BLOCKER_CAP = 49


class Breakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stack: int = Field(ge=0, le=20)
    must_haves: int = Field(ge=0, le=30)
    experience: int = Field(ge=0, le=20)
    role: int = Field(ge=0, le=20)
    location: int = Field(ge=0, le=10)

    def total(self) -> int:
        return self.stack + self.must_haves + self.experience + self.role + self.location


class ScoreIn(BaseModel):
    """One /hunt evaluation, as written to score.json."""

    model_config = ConfigDict(extra="forbid")
    breakdown: Breakdown
    score: int = Field(ge=0, le=100)
    match_level: MatchLevel | None = None  # derived from score if omitted
    must_haves_met: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    dominant_stack: str | None = None
    reasoning: str = Field(min_length=10, max_length=2000)

    @model_validator(mode="after")
    def _score_matches_breakdown(self) -> Self:
        expected = self.breakdown.total()
        if self.blockers:
            expected = min(expected, BLOCKER_CAP)
        if self.score != expected:
            cap = f" (capped at {BLOCKER_CAP} by blockers)" if self.blockers else ""
            raise ValueError(f"score {self.score} != breakdown total {expected}{cap}")
        return self


def level_for(score: int, thresholds: Triage) -> MatchLevel:
    if score >= thresholds.strong_min:
        return MatchLevel.STRONG
    if score >= thresholds.good_min:
        return MatchLevel.GOOD
    if score >= thresholds.possible_min:
        return MatchLevel.POSSIBLE
    return MatchLevel.LOW


def resolve_level(score_in: ScoreIn, thresholds: Triage) -> MatchLevel:
    """The level implied by the score; a stated level must agree with it."""
    implied = level_for(score_in.score, thresholds)
    if score_in.match_level is not None and score_in.match_level != implied:
        raise ValueError(
            f"match_level {score_in.match_level.value!r} disagrees with score "
            f"{score_in.score} (thresholds imply {implied.value!r})"
        )
    return implied
