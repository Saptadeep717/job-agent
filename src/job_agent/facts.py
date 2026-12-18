"""Candidate facts for application forms (private/facts.yaml).

Every field is optional: a missing answer is shown as "ASK" and must come from the user,
never guessed (AGENTS.md: unknown candidate facts -> ask).
"""

import re
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict


class Facts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    current_location: str | None = None
    country: str | None = None  # e.g. "India" (asked on most Greenhouse forms)
    current_company: str | None = None
    current_title: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None
    # Education, split so forms with separate School / Degree / Discipline fields can be filled.
    school: str | None = None
    degree: str | None = None  # e.g. "Bachelor of Engineering"
    field_of_study: str | None = None  # e.g. "Computer Science"
    gpa: str | None = None  # e.g. "8.5/10"
    graduation_year: int | None = None
    career_start: str | None = None  # "YYYY-MM"; total experience is computed from it
    notice_period: str | None = None
    current_ctc: str | None = None
    share_current_ctc: bool | None = None  # may forms see current CTC?
    expected_ctc: str | None = None
    willing_to_relocate: str | None = None
    work_authorization: str | None = None
    # "Have you worked here before?": your usual answer, and the companies where it is "Yes".
    worked_here_before: str | None = None  # usually "No"
    past_employers: list[str] = []

    def worked_at(self, company: str) -> str | None:
        """Answer to "have you worked for <company> before?" (None = unknown -> ask)."""
        name = _company_words(company)
        for past in self.past_employers:
            other = _company_words(past)
            shorter, longer = sorted((name, other), key=len)
            if shorter and longer[: len(shorter)] == shorter:
                return "Yes"
        return self.worked_here_before

    def total_experience(self, today: date | None = None) -> str | None:
        if not self.career_start:
            return None
        year, month = (int(p) for p in self.career_start.split("-"))
        today = today or date.today()
        months = (today.year - year) * 12 + (today.month - month)
        if months < 0:
            return None
        y, m = divmod(months, 12)
        parts = [f"{y} year{'s' if y != 1 else ''}"] if y else []
        if m or not y:
            parts.append(f"{m} month{'s' if m != 1 else ''}")
        return " ".join(parts) + f" (since {self.career_start})"

    def years_of_experience(self, today: date | None = None) -> str | None:
        """Decimal years, e.g. '1.4', for numeric 'years of experience' form fields."""
        if not self.career_start:
            return None
        year, month = (int(p) for p in self.career_start.split("-"))
        today = today or date.today()
        months = (today.year - year) * 12 + (today.month - month)
        return f"{max(months, 0) / 12:.1f}"

    def answers(self, today: date | None = None) -> list[tuple[str, str]]:
        """(question, answer) pairs; 'ASK' where the user hasn't provided a value."""
        hidden = self.share_current_ctc is False
        ctc = "prefer not to disclose" if hidden else self.current_ctc
        rows: list[tuple[str, str | int | None]] = [
            ("Full name", self.full_name),
            ("Email", self.email),
            ("Phone", self.phone),
            ("Current location", self.current_location),
            ("Country", self.country),
            ("Current company", self.current_company),
            ("Current title", self.current_title),
            ("LinkedIn", self.linkedin_url),
            ("GitHub", self.github_url),
            ("Portfolio", self.portfolio_url),
            ("School", self.school),
            ("Degree", self.degree),
            ("Field of study", self.field_of_study),
            ("GPA", self.gpa),
            ("Graduation year", self.graduation_year),
            ("Total experience", self.total_experience(today)),
            ("Notice period", self.notice_period),
            ("Current CTC", ctc),
            ("Expected CTC", self.expected_ctc),
            ("Willing to relocate", self.willing_to_relocate),
            ("Work authorization", self.work_authorization),
            ("Worked here before", self.worked_here_before),
        ]
        return [(q, "ASK" if a in (None, "") else str(a)) for q, a in rows]

    def missing(self) -> list[str]:
        return [q for q, a in self.answers() if a == "ASK"]


_COMPANY_NOISE = {"pvt", "private", "ltd", "limited", "inc", "llc", "llp", "corp", "co", "the"}


def _company_words(name: str) -> list[str]:
    """Words of a company name without legal suffixes. 'Example Tech Labs Pvt. Ltd.' and
    'Example' match as a word prefix; 'Tata Motors' and 'Tata Consultancy' do not."""
    return [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in _COMPANY_NOISE]


def load_facts(path: Path) -> Facts:
    if not path.is_file():
        return Facts()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Facts.model_validate(data)
