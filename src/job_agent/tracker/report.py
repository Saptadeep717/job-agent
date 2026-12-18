"""Run report (the summary from the original spec) and the tracker export rows (CSV here, Excel in
`tracker/excel.py`)."""

import csv
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from job_agent.apply.channel import how_to_apply
from job_agent.facts import Facts
from job_agent.models import ApplicationStatus, MatchLevel
from job_agent.pipeline.pay import PayView
from job_agent.profile import Profile
from job_agent.resume.versions import pick_version
from job_agent.tracker.models import Application, Evaluation, Job, Run
from job_agent.tracker.queries import pending_count


@dataclass
class TopJob:
    job_id: int
    company: str
    title: str
    score: int
    level: str
    link: str
    resume: str


@dataclass
class Report:
    since: datetime
    new_jobs: int = 0
    rejected: int = 0
    runs: int = 0
    levels: Counter[str] = field(default_factory=Counter)
    pending: int = 0
    prepared: int = 0  # resume ready, not yet submitted
    applied_in_period: int = 0
    applied_total: int = 0
    interviews: int = 0
    follow_ups_due: list[str] = field(default_factory=list)
    top: list[TopJob] = field(default_factory=list)
    missing_facts: list[str] = field(default_factory=list)
    source_errors: list[str] = field(default_factory=list)


def build_report(
    session: Session, profile: Profile, facts: Facts, hours: int, now: datetime | None = None
) -> Report:
    now = now or datetime.now(UTC)
    since = now - timedelta(hours=hours)
    rep = Report(since=since, missing_facts=facts.missing())

    runs = session.scalars(select(Run).where(Run.started_at >= since)).all()
    for run in runs:
        mode = str(run.stats.get("mode", ""))
        if mode == "fetch" or mode.startswith("import"):
            rep.runs += 1
            rep.new_jobs += int(run.stats.get("new_jobs", 0) or 0)
            rep.rejected += int(run.stats.get("rejected", 0) or 0)
            rep.source_errors += [str(e.get("message", "")) for e in run.errors][:5]

    evals = session.scalars(select(Evaluation).where(Evaluation.created_at >= since)).all()
    rep.levels = Counter(e.match_level.value for e in evals)
    rep.pending = pending_count(session)

    apps = session.scalars(select(Application).options(selectinload(Application.job))).all()
    today = now.date()
    for app in apps:
        if app.status is ApplicationStatus.RESUME_TAILORED:
            rep.prepared += 1
        if app.applied_at is not None:
            rep.applied_total += 1
            if app.applied_at >= since:
                rep.applied_in_period += 1
        if app.status is ApplicationStatus.INTERVIEW:
            rep.interviews += 1
        if (
            app.status is ApplicationStatus.APPLIED
            and app.follow_up_on is not None
            and app.follow_up_on <= today
        ):
            rep.follow_ups_due.append(f"#{app.job_id} {app.job.title}")

    rep.top = _top_unapplied(session, profile, limit=5)
    return rep


def _top_unapplied(session: Session, profile: Profile, limit: int) -> list[TopJob]:
    """Best current scores among active jobs not yet submitted (latest score per job)."""
    jobs = session.scalars(
        select(Job)
        .where(Job.is_active.is_(True))
        .options(
            selectinload(Job.company), selectinload(Job.evaluations), selectinload(Job.application)
        )
    ).all()
    ranked: list[TopJob] = []
    for job in jobs:
        if not job.evaluations:
            continue
        if job.application and job.application.applied_at is not None:
            continue
        latest = job.evaluations[-1]
        if latest.match_level not in (MatchLevel.STRONG, MatchLevel.GOOD):
            continue
        ranked.append(
            TopJob(
                job_id=job.id,
                company=job.company.name,
                title=job.title,
                score=latest.score,
                level=latest.match_level.value,
                link=job.apply_url or job.url,
                resume=pick_version(profile, job.title, job.description).name,
            )
        )
    ranked.sort(key=lambda t: -t.score)
    return ranked[:limit]


def render_markdown(rep: Report, hours: int, today: date) -> str:
    lv = rep.levels
    lines = [
        f"# Job agent report — {today.isoformat()} (last {hours} h)",
        "",
        f"1. New jobs discovered: **{rep.new_jobs}** ({rep.runs} fetch/import runs)",
        f"2. Strong matches scored: **{lv.get('strong', 0)}**",
        f"3. Good matches scored: **{lv.get('good', 0)}**"
        f" (possible {lv.get('possible', 0)}, low {lv.get('low', 0)})",
        f"4. Rejected by filters: **{rep.rejected}** (see rejected.csv in private/raw/)",
        f"5. Resumes prepared, awaiting your submission: **{rep.prepared}**",
        f"6. Applications submitted: **{rep.applied_in_period}** in period,"
        f" {rep.applied_total} total ({rep.interviews} interviews)",
        f"7. Jobs waiting to be scored: **{rep.pending}**",
        "",
        "## Top opportunities (not yet applied)",
    ]
    if rep.top:
        lines += [
            f"- #{t.job_id} **{t.company}** — {t.title} · {t.score} ({t.level}) · resume:"
            f" {t.resume} · {t.link}"
            for t in rep.top
        ]
    else:
        lines.append("- none scored Strong/Good yet — run `/hunt`")
    lines += ["", "## Blockers / missing information"]
    blockers = []
    if rep.follow_ups_due:
        blockers.append("Follow-ups due: " + "; ".join(rep.follow_ups_due))
    if rep.missing_facts:
        blockers.append("Fill in private/facts.yaml: " + ", ".join(rep.missing_facts))
    blockers += [f"Source error: {e}" for e in dict.fromkeys(rep.source_errors)]
    lines += [f"- {b}" for b in blockers] or ["- none"]
    return "\n".join(lines) + "\n"


EXPORT_COLUMNS = [
    "job_id", "company", "title", "location", "sources", "how_to_apply", "job_url", "apply_url",
    "date_posted",
    "date_discovered", "experience_min", "experience_max", "pay", "prescore", "score",
    "match_level",
    "scored_on",
    "technologies", "gaps", "blockers", "resume_version", "resume_path", "status",
    "prepared_on", "application_date", "confirmation_id", "follow_up_date", "last_update",
    "posting_closed_on",
    "active", "notes",
]  # fmt: skip


ExportRow = dict[str, object]  # typed values: int / str / date / None, keyed by EXPORT_COLUMNS


def export_rows(
    session: Session, tz: tzinfo = UTC, pay_view: PayView | None = None
) -> list[ExportRow]:
    """Every job in the tracker with its latest score and application state (CSV and Excel).

    Dates are calendar days in `tz` (the user's timezone), not UTC.
    """

    def day(dt: datetime | None) -> date | None:
        return dt.astimezone(tz).date() if dt else None

    jobs = session.scalars(
        select(Job)
        .options(
            selectinload(Job.company),
            selectinload(Job.evaluations),
            selectinload(Job.application),
            selectinload(Job.sightings),
        )
        .order_by(Job.id)
    ).all()
    rows: list[ExportRow] = []
    for j in jobs:
        e = j.evaluations[-1] if j.evaluations else None
        a = j.application
        rows.append(
            {
                "job_id": j.id,
                "company": j.company.name,
                "title": j.title,
                "location": j.location,
                "sources": ", ".join(sorted({s.source.value for s in j.sightings})),
                "job_url": j.url,
                "apply_url": j.apply_url,
                "how_to_apply": how_to_apply(j.apply_url or j.url),
                "date_posted": day(j.posted_at),
                "date_discovered": day(j.created_at),
                "experience_min": j.experience_min_years,
                "experience_max": j.experience_max_years,
                "pay": (pay_view or PayView()).describe(j.pay()),
                "prescore": j.prescore,
                "score": e.score if e else None,
                "match_level": e.match_level.value if e else None,
                "scored_on": day(e.created_at) if e else None,
                "technologies": ", ".join(j.stack_tags),
                "gaps": ", ".join(e.gaps) if e else None,
                "blockers": ", ".join(e.blockers) if e else None,
                "resume_version": a.variant if a else None,
                "resume_path": a.resume_path if a else None,
                "status": a.status.value if a else "discovered",
                "prepared_on": day(a.prepared_at) if a else None,
                "application_date": day(a.applied_at) if a else None,
                "confirmation_id": a.confirmation_ref if a else None,
                "follow_up_date": a.follow_up_on if a else None,
                "last_update": day(a.updated_at) if a else None,
                "posting_closed_on": day(j.closed_at),
                "active": j.is_active,
                "notes": a.notes if a else None,
            }
        )
    return rows


def _csv_value(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, date):
        return value.isoformat()
    return value


def export_csv(session: Session, path: Path, tz: tzinfo = UTC) -> int:
    """The whole tracker as plain CSV (one row per job)."""
    rows = export_rows(session, tz)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(EXPORT_COLUMNS)
        for row in rows:
            writer.writerow([_csv_value(row[c]) for c in EXPORT_COLUMNS])
    return len(rows)
