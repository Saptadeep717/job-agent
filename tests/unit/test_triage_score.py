"""The /hunt scoring contract, checked against the worked examples agreed with the user."""

from typing import Any

import pytest
from pydantic import ValidationError

from job_agent.models import MatchLevel
from job_agent.profile import Triage
from job_agent.triage.score import ScoreIn, level_for, resolve_level

THRESHOLDS = Triage()  # strong 80, good 65, possible 50


def _score(breakdown: dict[str, int], score: int, **kw: Any) -> ScoreIn:
    return ScoreIn.model_validate(
        {"breakdown": breakdown, "score": score, "reasoning": "worked example from planning", **kw}
    )


@pytest.mark.parametrize(
    ("name", "breakdown", "blockers", "score", "level"),
    [
        # 1. Backend SDE: Python+Go 2/2, must-haves 2/4, min 2 yrs, backend, Bengaluru
        ("backend sde", dict(stack=20, must_haves=15, experience=16, role=20, location=10), [], 81, MatchLevel.STRONG),
        # 2. Go/Python/Java/Node 3/4 = 75% of 20, must-haves 3/4
        ("3 of 4 stacks", dict(stack=15, must_haves=23, experience=20, role=20, location=10), [], 88, MatchLevel.STRONG),
        # 3. AI engineer: must-haves 3/5, min 3 yrs
        ("ai engineer", dict(stack=20, must_haves=18, experience=10, role=20, location=10), [], 78, MatchLevel.GOOD),
        # 4. Frontend-heavy full-stack: role fit 5
        ("frontend heavy", dict(stack=20, must_haves=23, experience=20, role=5, location=10), [], 78, MatchLevel.GOOD),
        # 5. Java-only backend: raw 70, capped at 49 by the blocker, still kept as LOW
        ("java only", dict(stack=0, must_haves=20, experience=20, role=20, location=10), ["Java required"], 49, MatchLevel.LOW),
    ],
)  # fmt: skip
def test_worked_examples(
    name: str, breakdown: dict[str, int], blockers: list[str], score: int, level: MatchLevel
) -> None:
    s = _score(breakdown, score, blockers=blockers)
    assert resolve_level(s, THRESHOLDS) is level, name


def test_score_must_equal_breakdown_total() -> None:
    with pytest.raises(ValidationError, match="breakdown total 81"):
        _score(dict(stack=20, must_haves=15, experience=16, role=20, location=10), 90)


def test_blocker_cap_is_enforced() -> None:
    with pytest.raises(ValidationError, match="capped at 49"):
        _score(
            dict(stack=0, must_haves=20, experience=20, role=20, location=10), 70, blockers=["x"]
        )


def test_part_limits_are_enforced() -> None:
    with pytest.raises(ValidationError):
        _score(dict(stack=25, must_haves=15, experience=16, role=20, location=10), 86)


def test_stated_level_must_agree_with_score() -> None:
    s = _score(
        dict(stack=20, must_haves=15, experience=16, role=20, location=10), 81, match_level="good"
    )
    with pytest.raises(ValueError, match="disagrees"):
        resolve_level(s, THRESHOLDS)


@pytest.mark.parametrize(
    ("score", "level"),
    [(100, MatchLevel.STRONG), (80, MatchLevel.STRONG), (79, MatchLevel.GOOD), (65, MatchLevel.GOOD),
     (64, MatchLevel.POSSIBLE), (50, MatchLevel.POSSIBLE), (49, MatchLevel.LOW), (0, MatchLevel.LOW)],
)  # fmt: skip
def test_level_boundaries(score: int, level: MatchLevel) -> None:
    assert level_for(score, THRESHOLDS) is level
