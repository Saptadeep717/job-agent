"""`apply <id>`: pick the resume version, copy it with the company name, gather answers.

Never submits anything (D-006): it prepares files and information; the user applies.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from job_agent.facts import Facts
from job_agent.models import ApplicationStatus
from job_agent.profile import Profile, ResumeVersion
from job_agent.resume.render import render_resume
from job_agent.resume.versions import (
    Renderer,
    link_or_copy,
    pick_version,
    version_by_name,
    version_pdf,
)
from job_agent.tracker.models import Application, Company, Job
from job_agent.tracker.queries import job_detail

# Statuses that must not be moved backwards by preparing again.
_AT_OR_AFTER_SUBMISSION = {
    ApplicationStatus.APPLIED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.INTERVIEW,
}
_ATS_HOSTS = {"greenhouse.io": "Greenhouse", "lever.co": "Lever", "ashbyhq.com": "Ashby"}
# Job sites (often reached via Google Jobs / Monid): you apply on the site itself.
_JOB_SITES = {
    "wellfound.com": "Wellfound", "instahyre.com": "Instahyre", "cutshort.io": "Cutshort",
    "shine.com": "Shine", "foundit.in": "foundit", "bebee.com": "BeBee",
    "glassdoor.": "Glassdoor", "hirist.": "Hirist", "iimjobs.com": "iimjobs",
    "internshala.com": "Internshala", "apna.co": "apna", "jobrapido.": "Jobrapido",
    "jobleads.": "JobLeads", "simplyhired.": "SimplyHired", "kitjob.": "KitJob",
    "talent500.": "Talent500", "uplers.com": "Uplers", "hiredoor.": "HireDoor",
}  # fmt: skip


@dataclass
class ApplyPlan:
    job_id: int
    company: str
    title: str
    link: str
    channel: str
    version: str
    resume_path: Path
    score: int | None
    level: str | None
    answers: list[tuple[str, str]]
    missing: list[str]
    warnings: list[str] = field(default_factory=list)


def application_channel(link: str) -> str:
    host = urlparse(link).netloc.lower()
    for suffix, name in _ATS_HOSTS.items():
        if host.endswith(suffix):
            return f"{name} form on the company board (form filling: step 8)"
    if "linkedin.com" in host:
        return "LinkedIn - apply manually (Easy Apply is never automated)"
    if "naukri.com" in host:
        return "Naukri - apply manually"
    if "indeed." in host:
        return "Indeed - follow through to the company site"
    for part, name in _JOB_SITES.items():
        if part in host:
            return f"{name} job site - apply there manually (may need an account)"
    return "company careers site"


def _warnings(session: Session, job: Job) -> list[str]:
    notes = []
    if not job.evaluations:
        notes.append("not scored yet - run /hunt first if you want a score")
    if job.application and job.application.status in _AT_OR_AFTER_SUBMISSION:
        notes.append(f"already {job.application.status.value} - status left unchanged")
    since = datetime.now(UTC) - timedelta(days=30)
    others = session.scalars(
        select(Job.title)
        .join(Application, Application.job_id == Job.id)
        .join(Company, Company.id == Job.company_id)
        .where(
            Company.id == job.company_id,
            Job.id != job.id,
            Application.status == ApplicationStatus.APPLIED,
            Application.applied_at >= since,
        )
    ).all()
    if others:
        notes.append(f"you applied to {job.company.name} in the last 30 days: {', '.join(others)}")
    return notes


def prepare_application(
    session: Session,
    job_id: int,
    profile: Profile,
    facts: Facts,
    output_dir: Path,
    *,
    version_name: str | None = None,
    renderer: Renderer = render_resume,
    today: date | None = None,
) -> ApplyPlan:
    job = job_detail(session, job_id)
    if job is None:
        raise LookupError(f"no job with id {job_id}")
    version: ResumeVersion = (
        version_by_name(profile, version_name)
        if version_name
        else pick_version(profile, job.title, job.description)
    )
    name = f"{profile.candidate.first_name} {profile.candidate.last_name}"
    base_pdf = version_pdf(version, output_dir / "versions", name, renderer)
    day = (today or date.today()).isoformat()
    target = output_dir / "applications" / day / profile.candidate.resume_filename(job.company.name)
    link_or_copy(base_pdf, target)  # company-named file, no duplicate bytes

    warnings = _warnings(session, job)
    if job.application is None:
        job.application = Application(status=ApplicationStatus.RESUME_TAILORED)
    elif job.application.status not in _AT_OR_AFTER_SUBMISSION:
        job.application.status = ApplicationStatus.RESUME_TAILORED
    job.application.variant = version.name
    job.application.resume_path = str(target)
    job.application.prepared_at = datetime.now(UTC)  # latest preparation
    session.flush()

    latest = job.evaluations[-1] if job.evaluations else None
    link = job.apply_url or job.url
    return ApplyPlan(
        job_id=job.id,
        company=job.company.name,
        title=job.title,
        link=link,
        channel=application_channel(link),
        version=version.name,
        resume_path=target,
        score=latest.score if latest else None,
        level=latest.match_level.value if latest else None,
        answers=facts.answers(today),
        missing=facts.missing(),
        warnings=warnings,
    )
