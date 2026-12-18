"""Read/write operations behind the triage commands (pending, save-score, show, gaps)."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, selectinload

from job_agent.models import ApplicationStatus, JobSource, MatchLevel
from job_agent.pipeline.pay import Pay, PayView
from job_agent.tracker.models import Application, Evaluation, Job, JobSighting, Run

EVALUATOR = "claude-code-triage"
DESCRIPTION_LIMIT = 12_000  # characters per job handed to /hunt; keeps context bounded


def _pending_filter(source: JobSource | None) -> list[Any]:
    conds: list[Any] = [Job.is_active.is_(True), ~exists().where(Evaluation.job_id == Job.id)]
    if source is not None:
        conds.append(exists().where(JobSighting.job_id == Job.id, JobSighting.source == source))
    return conds


def pending_jobs(session: Session, limit: int, source: JobSource | None = None) -> list[Job]:
    """Active jobs never scored, best pre-score first (ties: newest first).

    `source` limits to jobs seen on that source (e.g. monid, for the /deep-hunt skill)."""
    stmt = (
        select(Job)
        .where(*_pending_filter(source))
        .options(selectinload(Job.company), selectinload(Job.sightings))
        .order_by(Job.prescore.desc().nulls_last(), Job.posted_at.desc().nulls_last(), Job.id)
        .limit(limit)
    )
    return list(session.scalars(stmt))


_SUBMITTED = (ApplicationStatus.APPLIED, ApplicationStatus.REJECTED, ApplicationStatus.INTERVIEW)


def open_jobs(session: Session, limit: int, which: str = "all") -> tuple[list[Job], int]:
    """Active jobs not yet applied to: scored ones first (best score), then unscored ones by
    pre-score. `which`: all | scored | unscored. Returns (first `limit` jobs, total)."""
    stmt = (
        select(Job)
        .outerjoin(Application, Application.job_id == Job.id)
        .where(
            Job.is_active.is_(True),
            (Application.id.is_(None)) | (Application.status.not_in(_SUBMITTED)),
        )
        .options(
            selectinload(Job.company), selectinload(Job.sightings), selectinload(Job.evaluations)
        )
    )
    jobs = list(session.scalars(stmt))
    if which == "scored":
        jobs = [j for j in jobs if j.evaluations]
    elif which == "unscored":
        jobs = [j for j in jobs if not j.evaluations]

    def rank(j: Job) -> tuple[int, int, int]:
        if j.evaluations:
            return (0, -j.evaluations[-1].score, j.id)
        return (1, -(j.prescore if j.prescore is not None else -1), j.id)

    jobs.sort(key=rank)
    return jobs[:limit], len(jobs)


def pending_count(session: Session, source: JobSource | None = None) -> int:
    stmt = select(func.count(Job.id)).where(*_pending_filter(source))
    return session.scalar(stmt) or 0


def _pay_dict(pay: Pay | None, view: PayView) -> dict[str, Any] | None:
    if pay is None:
        return None
    return {
        "label": pay.label(),
        "in_your_currency": view.describe(pay),  # e.g. "$60k-$80k/yr (~53-70 LPA)"
        "min": pay.min,
        "max": pay.max,
        "currency": pay.currency,
    }


def job_to_dict(job: Job, *, full: bool = True, pay_view: PayView | None = None) -> dict[str, Any]:
    desc = job.description or ""
    return {
        "id": job.id,
        "company": job.company.name,
        "title": job.title,
        "location": job.location,
        "url": job.url,
        "apply_url": job.apply_url,
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        "prescore": job.prescore,
        "experience_min_years": job.experience_min_years,
        "experience_max_years": job.experience_max_years,
        "stack_tags": job.stack_tags,
        "pay": _pay_dict(
            job.pay(), pay_view or PayView()
        ),  # stated yearly pay; rule: midpoint vs the profile minimum
        "sources": sorted({s.source.value for s in job.sightings}),
        "description": (desc[:DESCRIPTION_LIMIT] if full else None),
        "description_truncated": len(desc) > DESCRIPTION_LIMIT,
    }


def save_evaluation(
    session: Session,
    job_id: int,
    *,
    score: int,
    level: MatchLevel,
    breakdown: dict[str, int],
    must_haves_met: list[str],
    gaps: list[str],
    blockers: list[str],
    dominant_stack: str | None,
    reasoning: str,
) -> Evaluation:
    job = session.get(Job, job_id)
    if job is None:
        raise LookupError(f"no job with id {job_id}")
    evaluation = Evaluation(
        job=job,
        score=score,
        match_level=level,
        breakdown=breakdown,
        must_haves_met=must_haves_met,
        gaps=gaps,
        blockers=blockers,
        dominant_stack=dominant_stack,
        reasoning=reasoning,
        evaluator=EVALUATOR,
    )
    session.add(evaluation)
    if job.application is None:
        job.application = Application(status=ApplicationStatus.EVALUATED)
    elif job.application.status is ApplicationStatus.DISCOVERED:
        job.application.status = ApplicationStatus.EVALUATED
    session.flush()
    return evaluation


def job_detail(session: Session, job_id: int) -> Job | None:
    stmt = (
        select(Job)
        .where(Job.id == job_id)
        .options(
            selectinload(Job.company),
            selectinload(Job.sightings),
            selectinload(Job.evaluations),
            selectinload(Job.application),
        )
    )
    return session.scalar(stmt)


@dataclass(frozen=True)
class GapReport:
    scored: int
    gaps: list[tuple[str, int]]
    blockers: list[tuple[str, int]]


def gap_report(session: Session, days: int, top: int = 15) -> GapReport:
    since = datetime.now(UTC) - timedelta(days=days)
    evals = session.scalars(select(Evaluation).where(Evaluation.created_at >= since)).all()
    gaps: Counter[str] = Counter()
    blockers: Counter[str] = Counter()
    for e in evals:
        gaps.update({g.strip().lower() for g in e.gaps if g.strip()})
        blockers.update({b.strip().lower() for b in e.blockers if b.strip()})
    return GapReport(len(evals), gaps.most_common(top), blockers.most_common(top))


def last_successful_fetch(session: Session, mode: str = "fetch") -> datetime | None:
    """Last successful run of one kind: "fetch" (free sources) or "monid" (kept separate)."""
    stmt = (
        select(Run.finished_at)
        .where(
            Run.kind == "discovery",
            Run.status == "succeeded",
            Run.stats["mode"].astext == mode,
            Run.finished_at.is_not(None),
        )
        .order_by(Run.finished_at.desc())
        .limit(1)
    )
    return session.scalar(stmt)


# --- application lifecycle (D-006: Applied only after the user confirms) -------------------

FOLLOW_UP_DAYS = 7
OUTCOMES = {"interview": ApplicationStatus.INTERVIEW, "rejected": ApplicationStatus.REJECTED}


def _job_or_raise(session: Session, job_id: int) -> Job:
    job = job_detail(session, job_id)
    if job is None:
        raise LookupError(f"no job with id {job_id}")
    return job


def mark_applied(session: Session, job_id: int, ref: str | None, now: datetime) -> Application:
    """Record a submission the user made. Refuses a second 'applied' for the same job."""
    job = _job_or_raise(session, job_id)
    app = job.application or Application()
    if job.application is None:
        job.application = app
    if app.status in (ApplicationStatus.APPLIED, *OUTCOMES.values()):
        raise ValueError(f"job #{job_id} is already {app.status.value} (applied {app.applied_at})")
    app.status = ApplicationStatus.APPLIED
    app.applied_at = now
    app.confirmation_ref = ref
    app.follow_up_on = (now + timedelta(days=FOLLOW_UP_DAYS)).date()
    session.flush()
    return app


def mark_outcome(session: Session, job_id: int, outcome: str, note: str | None) -> Application:
    if outcome not in OUTCOMES:
        raise ValueError(f"outcome must be one of: {', '.join(OUTCOMES)}")
    job = _job_or_raise(session, job_id)
    app = job.application
    if app is None or app.applied_at is None:
        raise ValueError(f"job #{job_id} has no recorded application; run `done` first")
    app.status = OUTCOMES[outcome]
    if note:
        app.notes = f"{app.notes}\n{note}" if app.notes else note
    session.flush()
    return app


def skip_job(session: Session, job_id: int, reason: str | None) -> Job:
    """Hide a job from the queue (inactive). Nothing is deleted; history is kept."""
    job = _job_or_raise(session, job_id)
    job.is_active = False
    if reason:
        if job.application is None:
            job.application = Application(status=ApplicationStatus.DISCOVERED)
        job.application.notes = f"skipped: {reason}"
    session.flush()
    return job


def list_applications(session: Session) -> list[tuple[Application, Job]]:
    stmt = (
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .options(selectinload(Job.company), selectinload(Job.evaluations))
        .order_by(Application.updated_at.desc())
    )
    return [(a, j) for a, j in session.execute(stmt).all()]
