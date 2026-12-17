"""ORM tables. Change them only together with an Alembic migration.

companies ─< jobs ─< job_sightings      (one canonical job, seen on many sources)
               ├─< evaluations          (scores; latest one is current)
               └── application (0..1)   (resume, status, submission record)
runs                                    (one row per automated/triage run)
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from job_agent.db import Base
from job_agent.models import ApplicationStatus, JobSource, MatchLevel
from job_agent.pipeline.pay import Pay


def _str_enum(enum_cls: type[Any], name: str) -> Enum:
    # Stored as VARCHAR + CHECK (not a native PG enum) so adding values is a simple migration.
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        values_callable=lambda e: [m.value for m in e],
        length=32,
        validate_strings=True,
        create_constraint=True,
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Company(TimestampMixin, Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200), unique=True)
    ats_type: Mapped[str | None] = mapped_column(String(32))  # greenhouse | lever | ashby
    ats_token: Mapped[str | None] = mapped_column(String(200))  # board slug for the ATS API
    careers_url: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    excluded: Mapped[bool] = mapped_column(default=False, server_default="false")

    jobs: Mapped[list["Job"]] = relationship(back_populates="company")


class Job(TimestampMixin, Base):
    """Canonical (deduplicated) job posting."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"))
    # TEXT, not VARCHAR(n): real postings exceed any fixed limit (e.g. 17-city locations).
    dedupe_key: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    apply_url: Mapped[str | None] = mapped_column(Text)  # official ATS link when known
    description: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    # Set when the job disappeared from its company board (filled/closed); cleared if it returns.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Rule-based parsing and pre-scoring (no LLM). Only jobs that passed the filters
    # are stored (D-019); rejected postings live in private/raw/ snapshots.
    experience_min_years: Mapped[int | None] = mapped_column(Integer)
    experience_max_years: Mapped[int | None] = mapped_column(Integer)
    stack_tags: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    prescore: Mapped[int | None] = mapped_column(Integer)
    # Stated pay range per year, in `pay_currency` units (D-027), e.g. 1_000_000 INR = 10 LPA.
    pay_min: Mapped[float | None] = mapped_column(Float)
    pay_max: Mapped[float | None] = mapped_column(Float)
    pay_currency: Mapped[str | None] = mapped_column(String(3))

    def pay(self) -> Pay | None:
        if self.pay_min is None or self.pay_max is None or not self.pay_currency:
            return None
        return Pay(self.pay_min, self.pay_max, self.pay_currency)

    company: Mapped[Company] = relationship(back_populates="jobs")
    sightings: Mapped[list["JobSighting"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    evaluations: Mapped[list["Evaluation"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="Evaluation.created_at"
    )
    application: Mapped["Application | None"] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("prescore IS NULL OR prescore BETWEEN 0 AND 100", name="prescore_range"),
        CheckConstraint(
            "experience_min_years IS NULL OR experience_max_years IS NULL "
            "OR experience_min_years <= experience_max_years",
            name="experience_range",
        ),
    )


class JobSighting(Base):
    """Where/when a job was seen. Unique per source posting."""

    __tablename__ = "job_sightings"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    source: Mapped[JobSource] = mapped_column(_str_enum(JobSource, "job_source"))
    source_job_id: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    job: Mapped[Job] = relationship(back_populates="sightings")

    __table_args__ = (UniqueConstraint("source", "source_job_id", name="uq_sighting_source_id"),)


class Evaluation(TimestampMixin, Base):
    """A score for a job. Multiple allowed (re-scoring); the latest is current."""

    __tablename__ = "evaluations"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    score: Mapped[int] = mapped_column(Integer)
    match_level: Mapped[MatchLevel] = mapped_column(_str_enum(MatchLevel, "match_level"))
    must_haves_met: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    gaps: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    blockers: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    dominant_stack: Mapped[str | None] = mapped_column(String(32))
    # Points per rubric part: stack, must_haves, experience, role, location (sums to score).
    breakdown: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, server_default="{}")
    reasoning: Mapped[str | None] = mapped_column(Text)
    evaluator: Mapped[str] = mapped_column(String(64))  # e.g. "claude-code-triage"

    job: Mapped[Job] = relationship(back_populates="evaluations")

    __table_args__ = (CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),)


class Application(TimestampMixin, Base):
    """At most one application per job (prevents duplicate applications)."""

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True)
    status: Mapped[ApplicationStatus] = mapped_column(
        _str_enum(ApplicationStatus, "application_status"),
        default=ApplicationStatus.DISCOVERED,
        server_default=ApplicationStatus.DISCOVERED.value,
    )
    variant: Mapped[str | None] = mapped_column(String(64))  # e.g. "backend/python"
    resume_path: Mapped[str | None] = mapped_column(Text)  # under private/output/
    cover_letter_path: Mapped[str | None] = mapped_column(Text)
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # `apply`
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmation_ref: Mapped[str | None] = mapped_column(String(200))
    follow_up_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    job: Mapped[Job] = relationship(back_populates="application")

    __table_args__ = (
        # D-006: "applied" requires a recorded submission time.
        CheckConstraint(
            "status <> 'applied' OR applied_at IS NOT NULL", name="applied_needs_timestamp"
        ),
    )


class Run(Base):
    """One automated discovery run or triage session, with per-stage counts and errors."""

    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))  # "discovery" | "triage"
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="running", server_default="running")
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")

    __table_args__ = (
        CheckConstraint("status IN ('running','succeeded','failed')", name="run_status"),
        CheckConstraint("kind IN ('discovery','triage')", name="run_kind"),
    )
