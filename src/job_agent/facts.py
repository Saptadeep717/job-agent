"""Candidate facts for application forms (private/facts.yaml).

Every field is optional: a missing answer is shown as "ASK" and must come from the user,
never guessed (AGENTS.md: unknown candidate facts -> ask).
"""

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
    current_company: str | None = None
    current_title: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None
    degree: str | None = None
    graduation_year: int | None = None
    career_start: str | None = None  # "YYYY-MM"; total experience is computed from it
    notice_period: str | None = None
    current_ctc: str | None = None
    share_current_ctc: bool | None = None  # may forms see current CTC?
    expected_ctc: str | None = None
    willing_to_relocate: str | None = None
    work_authorization: str | None = None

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
            ("Current company", self.current_company),
            ("Current title", self.current_title),
            ("LinkedIn", self.linkedin_url),
            ("GitHub", self.github_url),
            ("Portfolio", self.portfolio_url),
            ("Degree", self.degree),
            ("Graduation year", self.graduation_year),
            ("Total experience", self.total_experience(today)),
            ("Notice period", self.notice_period),
            ("Current CTC", ctc),
            ("Expected CTC", self.expected_ctc),
            ("Willing to relocate", self.willing_to_relocate),
            ("Work authorization", self.work_authorization),
        ]
        return [(q, "ASK" if a in (None, "") else str(a)) for q, a in rows]

    def missing(self) -> list[str]:
        return [q for q, a in self.answers() if a == "ASK"]


def load_facts(path: Path) -> Facts:
    if not path.is_file():
        return Facts()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Facts.model_validate(data)
