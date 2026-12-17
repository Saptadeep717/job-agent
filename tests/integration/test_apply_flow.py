"""apply -> done -> mark lifecycle against a real PostgreSQL (rolled back after each test)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from job_agent.apply.prep import prepare_application
from job_agent.db import make_engine
from job_agent.facts import Facts
from job_agent.models import ApplicationStatus, JobSource
from job_agent.models import Job as JobIn
from job_agent.pipeline.filters import FilterResult
from job_agent.profile import Location, load_profile
from job_agent.tracker.models import Job
from job_agent.tracker.queries import (
    list_applications,
    mark_applied,
    mark_outcome,
    pending_jobs,
    skip_job,
)
from job_agent.tracker.repository import Candidate, JobRepository

pytestmark = pytest.mark.integration
ROOT = Path(__file__).parents[2]
PROFILE = load_profile(ROOT / "config" / "profile.example.yaml")


@pytest.fixture
def session() -> Iterator[Session]:
    with make_engine().connect() as conn:
        trans = conn.begin()
        s = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield s
        finally:
            s.close()
            trans.rollback()


def _fake_render(src: Path, out: Path, name: str) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"%PDF fake " + name.encode())
    return out


def _job(session: Session, n: int, title: str = "Backend Engineer", desc: str = "Python") -> int:
    item = JobIn(
        source=JobSource.GREENHOUSE,
        source_job_id=f"af-{n}",
        company=f"Apply Flow Co {n}",
        title=title,
        location="Bengaluru",
        url=f"https://job-boards.greenhouse.io/afc/jobs/{n}",
        apply_url=f"https://job-boards.greenhouse.io/afc/jobs/{n}",
        description=desc,
    )
    repo = JobRepository(session, [Location(name="Bengaluru")])
    repo.upsert([Candidate(item, FilterResult(passed=True), 50)])
    return next(j.id for j in pending_jobs(session, 1000) if j.title == title)


def _prepare(session: Session, job_id: int, tmp_path: Path) -> Path:
    # Point the example profile's resume versions at temp HTML files.
    versions = []
    for v in PROFILE.resumes.versions:
        html = tmp_path / f"{v.name}.html"
        html.write_text("<h1>x</h1>")
        versions.append(v.model_copy(update={"path": html}))
    profile = PROFILE.model_copy(
        update={"resumes": PROFILE.resumes.model_copy(update={"versions": versions})}
    )
    plan = prepare_application(
        session,
        job_id,
        profile,
        Facts(full_name="Jane Doe"),
        tmp_path / "out",
        renderer=_fake_render,
        today=date(2026, 12, 18),
    )
    assert plan.channel.startswith("Greenhouse")
    return plan.resume_path


def test_apply_prepares_named_copy_and_tracks_status(session: Session, tmp_path: Path) -> None:
    job_id = _job(session, 1, title="Full Stack Engineer", desc="React, Next.js, Python")
    path = _prepare(session, job_id, tmp_path)
    assert path == tmp_path / "out/applications/2026-12-18/Jane_Doe_SDE1_ApplyFlowCo1.pdf"
    assert path.read_bytes().startswith(b"%PDF")
    job = session.get(Job, job_id)
    assert job is not None
    assert job.application is not None
    assert job.application.status is ApplicationStatus.RESUME_TAILORED
    assert job.application.variant == "fullstack"
    assert job.application.prepared_at is not None  # drives "Prepared on" in the tracker


def test_done_records_submission_once(session: Session, tmp_path: Path) -> None:
    job_id = _job(session, 2)
    _prepare(session, job_id, tmp_path)
    app = mark_applied(session, job_id, "GH-123", datetime(2026, 12, 18, tzinfo=UTC))
    assert app.status is ApplicationStatus.APPLIED
    assert app.follow_up_on == date(2026, 12, 25)
    with pytest.raises(ValueError, match="already applied"):
        mark_applied(session, job_id, None, datetime(2026, 12, 19, tzinfo=UTC))

    # Preparing again must not move an applied job backwards.
    _prepare(session, job_id, tmp_path)
    assert app.status is ApplicationStatus.APPLIED


def test_outcome_requires_a_recorded_application(session: Session) -> None:
    job_id = _job(session, 3)
    with pytest.raises(ValueError, match="run `done` first"):
        mark_outcome(session, job_id, "interview", None)
    mark_applied(session, job_id, None, datetime(2026, 12, 18, tzinfo=UTC))
    assert (
        mark_outcome(session, job_id, "interview", "HR call").status is ApplicationStatus.INTERVIEW
    )
    with pytest.raises(ValueError, match="outcome must be"):
        mark_outcome(session, job_id, "ghosted", None)


def test_skip_hides_from_queue_without_deleting(session: Session) -> None:
    job_id = _job(session, 4)
    skip_job(session, job_id, "not interested")
    assert job_id not in [j.id for j in pending_jobs(session, 1000)]
    job = session.get(Job, job_id)
    assert job is not None
    assert job.is_active is False
    assert any(j.id == job_id for _, j in list_applications(session))
