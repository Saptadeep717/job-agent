"""Optional self-identification answers (private/voluntary.yaml) — off unless the user opts in.

Gender, race, veteran, disability and similar questions are voluntary and the user's own
choice. `fill` leaves them alone unless this file exists with `enabled: true`; then it answers
only the categories the user filled in (or `default`, e.g. "Prefer not to say"). Claude never
drafts these. Consent boxes are never ticked, opted in or not.
"""

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

# Order matters: "sexual orientation" / "transgender" before the generic gender rule.
_CATEGORIES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"pronoun", re.I), "pronouns"),
    (re.compile(r"sexual orientation", re.I), "sexual_orientation"),
    (re.compile(r"transgender", re.I), "transgender"),
    (re.compile(r"gender|^\s*sex\b", re.I), "gender"),
    (re.compile(r"hispanic|latin[oax]", re.I), "hispanic_latino"),
    (re.compile(r"\brace\b|ethnic", re.I), "race_ethnicity"),
    (re.compile(r"veteran", re.I), "veteran_status"),
    (re.compile(r"disabilit", re.I), "disability_status"),
]
_DECLINE = re.compile(r"decline|prefer not|don'?t wish|do not wish|rather not", re.I)
# The many ways forms say "I'd rather not answer"; tried when the user's answer is a decline.
DECLINE_OPTIONS = [
    "Decline to self-identify", "Decline to self identify", "I don't wish to answer",
    "I do not wish to answer", "Prefer not to say", "Prefer not to answer", "Decline to state",
    "I prefer not to answer",
]  # fmt: skip


class Voluntary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    gender: str | None = None
    pronouns: str | None = None
    race_ethnicity: str | None = None
    hispanic_latino: str | None = None
    veteran_status: str | None = None
    disability_status: str | None = None
    sexual_orientation: str | None = None
    transgender: str | None = None
    default: str | None = None  # used for any of the above left empty, e.g. "Prefer not to say"

    def answer_for(self, question: str) -> list[str]:
        """Candidate answers for a self-identification question ([] = leave it to the user)."""
        if not self.enabled:
            return []
        category = next((key for rx, key in _CATEGORIES if rx.search(question)), None)
        if category is None:
            return []  # e.g. a demographic-survey consent box: never answered
        value = getattr(self, category) or self.default
        if not value:
            return []
        return [value, *DECLINE_OPTIONS] if _DECLINE.search(value) else [value]


def load_voluntary(path: Path) -> Voluntary:
    if not path.is_file():
        return Voluntary()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Voluntary.model_validate(data)
