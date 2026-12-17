"""Core domain models shared across pipeline stages."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class JobSource(StrEnum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"
    LINKEDIN = "linkedin"
    NAUKRI = "naukri"
    INDEED = "indeed"
    GMAIL_ALERT = "gmail_alert"  # job links read from LinkedIn/Naukri alert emails (/hunt)
    MANUAL = "manual"  # links the user pastes (`job-agent import`)
    MONID = "monid"  # Google Jobs via the Monid gateway (`fetch-deep`, paid, D-025)
    YC = "yc"
    WELLFOUND = "wellfound"


class MatchLevel(StrEnum):
    STRONG = "strong"  # >= 80
    GOOD = "good"  # 65-79
    POSSIBLE = "possible"  # 50-64
    LOW = "low"  # < 50, or capped at 49 by a hard blocker. Ranked low, never removed.


class ApplicationStatus(StrEnum):
    DISCOVERED = "discovered"
    EVALUATED = "evaluated"
    RESUME_TAILORED = "resume_tailored"
    FORM_COMPLETED = "form_completed"
    AWAITING_APPROVAL = "awaiting_approval"
    APPLIED = "applied"  # set only after the user confirms submission (D-006)
    REJECTED = "rejected"
    INTERVIEW = "interview"


class Job(BaseModel):
    """A job posting normalised from any source."""

    model_config = ConfigDict(frozen=True)

    source: JobSource
    source_job_id: str = Field(min_length=1)
    company: str = Field(min_length=1)
    title: str = Field(min_length=1)
    location: str | None = None
    url: HttpUrl
    apply_url: HttpUrl | None = None  # official ATS URL when known
    posted_at: datetime | None = None
    description: str | None = None
