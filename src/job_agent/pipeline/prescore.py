"""Deterministic 0-100 pre-score used to rank filtered jobs for /hunt (D-017). No LLM.

Weights (sum 100): stack coverage 30, title fit 25, priority company 20, freshness 15,
experience fit 10. Stack coverage = your stack families found / all stack families found
(e.g. Go, Python, Java, Node -> 3 of 4 = 75%), matching the /hunt rubric. Strong titles and
stack families come from the profile (`prescore:` section), so any role can be ranked.
Staffing/recruitment agencies get a penalty so they rank below real employers
(they are kept, not hidden: some post genuine roles).
"""

import re
from datetime import UTC, datetime

from job_agent.models import Job
from job_agent.pipeline.filters import FilterResult
from job_agent.pipeline.normalise import normalise_company
from job_agent.pipeline.pay import Pay, convert
from job_agent.profile import Profile

STAFFING_PENALTY = 25
_STAFFING = re.compile(
    r"\b(staffing|recruit(?:ment|ers|ing)?|consult(?:ing|ants|ancy)|manpower|placements?|"
    r"talent (?:services|solutions)|hr (?:services|solutions)|outsourcing|executive search)\b",
    re.I,
)


def is_staffing_agency(company: str) -> bool:
    return bool(_STAFFING.search(company))


UNKNOWN_STACK_POINTS = 12  # no stack mentioned at all: neutral, not zero


def _stack_points(tags: list[str], others: list[str], families: dict[str, set[str]]) -> int:
    """Families of your stacks found / (those + non-target stacks found), scaled to 30."""
    mine = sum(1 for members in families.values() if members & set(tags))
    total = mine + len(set(others))
    if total == 0:
        return UNKNOWN_STACK_POINTS
    return round(30 * mine / total)


def _freshness_points(posted_at: datetime | None, now: datetime) -> int:
    if posted_at is None:
        return 5
    age_days = (now - posted_at).total_seconds() / 86400
    if age_days <= 1:
        return 15
    if age_days <= 3:
        return 10
    if age_days <= 7:
        return 5
    return 0


def _experience_points(exp_min: int | None) -> int:
    if exp_min is None:
        return 5
    return {0: 10, 1: 10, 2: 8, 3: 5}.get(exp_min, 0)


LOW_PAY_PENALTY = 25


HIGH_PAY_BONUS = 10  # stated pay >= 2x your minimum (e.g. a remote job paid in dollars)
GOOD_PAY_BONUS = 5  # >= 1.5x


def _comparable(
    pay: Pay | None, minimum: Pay | None, rates: dict[str, float] | None
) -> tuple[Pay, Pay] | None:
    if pay is None or minimum is None:
        return None
    converted = convert(pay, minimum.currency, rates or {})
    return (converted, minimum) if converted else None


def pay_below_minimum(
    pay: Pay | None, minimum: Pay | None, rates: dict[str, float] | None = None
) -> bool:
    """Stated pay (converted with your rates if needed) has a midpoint below the minimum.

    A currency without a rate is not compared: the job is left alone (D-027)."""
    pair = _comparable(pay, minimum, rates)
    return pair is not None and pair[0].mid < pair[1].min


def pay_points(pay: Pay | None, minimum: Pay | None, rates: dict[str, float] | None) -> int:
    """Pre-score points for pay vs your minimum: -25 below, +5 at 1.5x, +10 at 2x, else 0."""
    pair = _comparable(pay, minimum, rates)
    if pair is None or pair[1].min <= 0:
        return 0
    ratio = pair[0].mid / pair[1].min
    if ratio < 1:
        return -LOW_PAY_PENALTY
    if ratio >= 2:
        return HIGH_PAY_BONUS
    return GOOD_PAY_BONUS if ratio >= 1.5 else 0


def prescore(job: Job, result: FilterResult, profile: Profile, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    strong = profile.prescore.strong_title_keywords
    title_low = job.title.lower()
    is_strong = any(re.search(rf"(?<![\w]){re.escape(k)}(?![\w])", title_low) for k in strong)
    title_points = 25 if is_strong else 15
    company = normalise_company(job.company)
    priority = {normalise_company(c) for c in profile.targets.priority_companies}
    priority_points = 20 if company in priority else 0
    total = (
        _stack_points(result.stack_tags, result.other_stacks, profile.stack_families())
        + title_points
        + priority_points
        + _freshness_points(job.posted_at, now)
        + _experience_points(result.experience_min)
        - (STAFFING_PENALTY if is_staffing_agency(job.company) else 0)
        + pay_points(result.pay, profile.targets.minimum_pay(), profile.targets.pay_rates)
    )
    return max(0, min(100, total))
