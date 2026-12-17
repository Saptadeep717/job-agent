"""Candidate profile: targets, filters and triage settings (loaded from private/profile.yaml).

Everything candidate-specific lives here so the engine stays candidate-agnostic (D-001).
A public example lives at config/profile.example.yaml.
"""

import re
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from job_agent.pipeline.pay import Pay, PayView, lpa, parse_pay
from job_agent.stacks import canonical_stacks


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Candidate(_Strict):
    first_name: str = Field(min_length=1)
    last_name: str = Field(min_length=1)
    role_tag: str = Field(default="SDE1", pattern=r"^[A-Za-z0-9]+$")

    def resume_filename(self, company: str) -> str:
        """`{First}_{Last}_{RoleTag}_{Company}.pdf` with the company name sanitised (D-009)."""
        # Capitalise each word's first letter but keep the rest as written (OpenAI stays OpenAI).
        words = ["".join(ch for ch in w if ch.isalnum()) for w in company.split()]
        safe = "".join(w[:1].upper() + w[1:] for w in words if w) or "Company"
        return f"{self.first_name}_{self.last_name}_{self.role_tag}_{safe}.pdf"


class Location(_Strict):
    name: str
    aliases: list[str] = Field(default_factory=list)

    def all_names(self) -> list[str]:
        return [self.name.lower(), *(a.lower() for a in self.aliases)]


def _as_pay_text(value: str) -> str:
    """'$120k' alone has no period; a profile minimum is always yearly, so say so."""
    return f"salary: {value}"


class Targets(_Strict):
    title_keywords: list[str] = Field(min_length=1)
    exclude_title_words: list[str] = Field(default_factory=list)
    locations: list[Location] = Field(min_length=1)
    country: str = Field(default="India", min_length=2)  # job-site searches + remote check
    allow_remote: bool = True  # keep remote roles located in `country`
    max_experience_years: int = Field(ge=0, le=15)
    # Minimum yearly pay, written like a job post: "10 LPA", "$120k a year", "€60,000 per year".
    # A job whose stated pay (same currency) has a lower midpoint ranks low; never removed (D-027).
    min_pay: str | None = None
    min_pay_lpa: float | None = Field(default=None, ge=0, le=500)  # older form of "<n> LPA"
    # Your exchange rates: 1 unit of each currency = this many of your min_pay currency, e.g.
    # {USD: 88} for an INR minimum. Lets "$60k a year" be compared and boosted. You keep them
    # current; currencies without a rate are shown but not compared.
    pay_rates: dict[str, float] = Field(default_factory=dict)
    # Also keep remote roles open worldwide / in your region (APAC, Asia), when nothing in the
    # post restricts them to another country ("US only", "must be based in the US", ...).
    allow_remote_worldwide: bool = False

    @field_validator("min_pay")
    @classmethod
    def _readable_min_pay(cls, value: str | None) -> str | None:
        if value is not None and value.strip() and parse_pay(_as_pay_text(value)) is None:
            raise ValueError(
                f"min_pay {value!r} not understood; write it like '10 LPA', '$120k a year' "
                "or '€60,000 per year'"
            )
        return value.strip() if value else None

    @field_validator("pay_rates")
    @classmethod
    def _valid_rates(cls, rates: dict[str, float]) -> dict[str, float]:
        out: dict[str, float] = {}
        for code, rate in rates.items():
            key = code.strip().upper()
            if not re.fullmatch(r"[A-Z]{3}", key) or rate <= 0:
                raise ValueError(f"pay_rates: {code}: {rate} (use a 3-letter code and a rate > 0)")
            out[key] = float(rate)
        return out

    def pay_view(self) -> PayView:
        minimum = self.minimum_pay()
        return PayView(minimum.currency if minimum else None, tuple(sorted(self.pay_rates.items())))

    def minimum_pay(self) -> Pay | None:
        """The minimum as a yearly Pay (from `min_pay`, else `min_pay_lpa`), or None."""
        if self.min_pay:
            return parse_pay(_as_pay_text(self.min_pay))
        return lpa(self.min_pay_lpa) if self.min_pay_lpa is not None else None

    target_stacks: list[str] = Field(min_length=1)
    skip_stacks: list[str] = Field(default_factory=list)
    # Dream companies: boosted in the pre-score, whatever source the job came from.
    priority_companies: list[str] = Field(default_factory=list)

    @field_validator(
        "title_keywords",
        "exclude_title_words",
        "target_stacks",
        "skip_stacks",
        "priority_companies",
    )
    @classmethod
    def _lowercase(cls, values: list[str]) -> list[str]:
        return [v.strip().lower() for v in values if v.strip()]


class ResumeVersion(_Strict):
    name: str
    path: Path  # relative to the repo root, under private/
    trigger_keywords: list[str] = Field(default_factory=list)  # empty = default version


class Resumes(_Strict):
    versions: list[ResumeVersion] = Field(min_length=1)

    @model_validator(mode="after")
    def _exactly_one_default(self) -> Self:
        defaults = [v.name for v in self.versions if not v.trigger_keywords]
        if len(defaults) != 1:
            raise ValueError(f"exactly one resume version must have no triggers, got {defaults}")
        return self


DEFAULT_ROLE_FIT = {
    "core target role": 20,
    "closely related role": 16,
    "adjacent role": 12,
    "loosely related role": 8,
    "different discipline": 5,
}


class Triage(_Strict):
    score_top_n: int = Field(default=15, ge=1, le=100)
    # Points (0-20) /hunt gives for role fit, by kind of role. Edit to match your field.
    role_fit: dict[str, int] = Field(default_factory=lambda: dict(DEFAULT_ROLE_FIT))
    strong_min: int = Field(default=80, ge=0, le=100)
    good_min: int = Field(default=65, ge=0, le=100)
    possible_min: int = Field(default=50, ge=0, le=100)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not self.strong_min > self.good_min > self.possible_min:
            raise ValueError("thresholds must satisfy strong_min > good_min > possible_min")
        bad = {k: v for k, v in self.role_fit.items() if not 0 <= v <= 20}
        if bad or not self.role_fit:
            raise ValueError(f"role_fit needs at least one entry, each 0-20 (bad: {bad})")
        return self


class PreScore(_Strict):
    """Ranking knobs for the deterministic pre-score (D-017)."""

    # Titles containing any of these get full title points (others get partial points).
    strong_title_keywords: list[str] = Field(default_factory=list)
    # Groups of interchangeable stacks, e.g. {"python": ["python", "django"]}. Coverage counts
    # families, so Django + Python count once. Empty = each target stack is its own family.
    stack_families: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("strong_title_keywords")
    @classmethod
    def _lower_titles(cls, values: list[str]) -> list[str]:
        return [v.strip().lower() for v in values if v.strip()]

    @field_validator("stack_families")
    @classmethod
    def _lower_families(cls, families: dict[str, list[str]]) -> dict[str, list[str]]:
        return {k: [m.strip().lower() for m in v if m.strip()] for k, v in families.items()}


class JobSpySearch(_Strict):
    search_terms: list[str] = Field(min_length=1)
    # LinkedIn rate-limits logged-out search (its jobs come via alert emails, D-020); Naukri is
    # India-only. Indeed works in most countries, so it is the safe default.
    sites: list[str] = Field(default_factory=lambda: ["indeed"])
    hours_old: int = Field(default=24, ge=1, le=168)
    results_per_search: int = Field(default=25, ge=1, le=100)


class Profile(_Strict):
    candidate: Candidate
    targets: Targets
    resumes: Resumes
    triage: Triage = Triage()
    prescore: PreScore = PreScore()
    jobspy: JobSpySearch

    def stack_families(self) -> dict[str, set[str]]:
        """Interchangeable stacks grouped; spellings merged ("nodejs" == "node.js")."""
        if self.prescore.stack_families:
            return {k: set(canonical_stacks(v)) for k, v in self.prescore.stack_families.items()}
        return {s: {s} for s in canonical_stacks(self.targets.target_stacks)}


def load_profile(path: Path) -> Profile:
    """Load and validate the profile. Raises a clear error naming the file on failure."""
    if not path.is_file():
        raise FileNotFoundError(f"profile not found: {path} (copy config/profile.example.yaml)")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    try:
        return Profile.model_validate(data)
    except ValueError as exc:
        raise ValueError(f"invalid profile {path}: {exc}") from exc
