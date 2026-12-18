"""Triage queries against a real PostgreSQL (each test rolled back)."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from job_agent.db import make_engine
from job_agent.models import ApplicationStatus, JobSource, MatchLevel
from job_agent.models import Job as JobIn
from job_agent.pipeline.filters import FilterResult
from job_agent.profile import Location
from job_agent.tracker.models import Run
from job_agent.tracker.queries import (
    gap_report,
    last_successful_fetch,
    mark_applied,
    open_jobs,
    pending_jobs,
    save_evaluation,
)
from job_agent.tracker.repository import Candidate, JobRepository

pytestmark = pytest.mark.integration
LOCS = [Location(name="Bengaluru")]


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


def _add(session: Session, n: int, prescore: int) -> int:
    job = JobIn(
        source=JobSource.ASHBY,
        source_job_id=f"tq-{n}",
        company=f"Triage Test Co {n}",
        title=f"Backend Engineer {n}",
        location="Bengaluru",
        url=f"https://jobs.ashbyhq.com/t/{n}",
    )
    JobRepository(session, LOCS).upsert([Candidate(job, FilterResult(passed=True), prescore)])
    return next(j.id for j in pending_jobs(session, 500) if j.title == job.title)


def _save(session: Session, job_id: int, gaps: list[str]) -> None:
    save_evaluation(
        session,
        job_id,
        score=81,
        level=MatchLevel.STRONG,
        breakdown={"stack": 20, "must_haves": 15, "experience": 16, "role": 20, "location": 10},
        must_haves_met=["python"],
        gaps=gaps,
        blockers=[],
        dominant_stack="python",
        reasoning="integration test",
    )


def test_pending_orders_by_prescore_and_excludes_scored(session: Session) -> None:
    low, high = _add(session, 1, 10), _add(session, 2, 99)
    ids = [j.id for j in pending_jobs(session, 500)]
    assert ids.index(high) < ids.index(low)

    _save(session, high, gaps=["Kubernetes"])
    ids = [j.id for j in pending_jobs(session, 500)]
    assert high not in ids
    assert low in ids


def test_saving_a_score_creates_an_evaluated_application(session: Session) -> None:
    job_id = _add(session, 3, 50)
    _save(session, job_id, gaps=[])
    from job_agent.tracker.models import Job

    job = session.get(Job, job_id)
    assert job is not None
    assert job.application is not None
    assert job.application.status is ApplicationStatus.EVALUATED


def test_gap_report_counts_each_skill_once_per_job(session: Session) -> None:
    before = dict(gap_report(session, days=1).gaps)
    a, b = _add(session, 4, 50), _add(session, 5, 50)
    _save(session, a, gaps=["Kubernetes", "kubernetes ", "gRPC"])
    _save(session, b, gaps=["Kubernetes"])
    after = dict(gap_report(session, days=1, top=500).gaps)
    assert after["kubernetes"] - before.get("kubernetes", 0) == 2
    assert after["grpc"] - before.get("grpc", 0) == 1


def test_save_unknown_job_raises(session: Session) -> None:
    with pytest.raises(LookupError):
        _save(session, 10_000_000, gaps=[])


def test_last_successful_fetch_ignores_refilter_and_failed_runs(session: Session) -> None:
    future = datetime.now(UTC) + timedelta(days=3650)  # newer than any real run
    session.add_all(
        [
            Run(kind="discovery", status="succeeded", finished_at=future, stats={"mode": "fetch"}),
            Run(
                kind="discovery",
                status="succeeded",
                finished_at=future + timedelta(hours=1),
                stats={"mode": "refilter:7d"},
            ),
            Run(
                kind="discovery",
                status="failed",
                finished_at=future + timedelta(hours=2),
                stats={"mode": "fetch"},
            ),
        ]
    )
    session.flush()
    assert last_successful_fetch(session) == future


def test_deactivate_only_when_all_postings_fail(session: Session) -> None:
    from job_agent.tracker.models import Job

    job_id = _add(session, 6, 50)
    repo = JobRepository(session, LOCS)
    key = (JobSource.ASHBY, "tq-6")
    assert repo.deactivate_rejected(rejected={key}, passed={key}) == 0
    assert repo.deactivate_rejected(rejected={key}, passed=set()) == 1
    job = session.get(Job, job_id)
    assert job is not None
    assert job.is_active is False


def test_monid_runs_are_tracked_separately_from_fetch(session: Session) -> None:
    # /hunt's `fetch --if-stale` must not be skipped because Monid ran (and vice versa).
    future = datetime.now(UTC) + timedelta(days=3650)
    session.add_all(
        [
            Run(kind="discovery", status="succeeded", finished_at=future, stats={"mode": "fetch"}),
            Run(
                kind="discovery",
                status="succeeded",
                finished_at=future + timedelta(hours=5),
                stats={"mode": "monid"},
            ),
        ]
    )
    session.flush()
    assert last_successful_fetch(session) == future
    assert last_successful_fetch(session, mode="monid") == future + timedelta(hours=5)


def test_pending_can_be_limited_to_monid_jobs(session: Session) -> None:
    from job_agent.tracker.queries import pending_count

    _add(session, 20, 60)  # an Ashby job
    monid_job = JobIn(
        source=JobSource.MONID,
        source_job_id="tq-monid-1",
        company="Triage Monid Co",
        title="Platform Engineer",
        location="Bengaluru",
        url="https://in.linkedin.com/jobs/view/123",
    )
    JobRepository(session, LOCS).upsert([Candidate(monid_job, FilterResult(passed=True), 40)])
    only = pending_jobs(session, 500, JobSource.MONID)
    assert "Platform Engineer" in {j.title for j in only}
    assert "Backend Engineer 20" not in {j.title for j in only}
    assert pending_count(session, JobSource.MONID) == len(only)


def test_open_jobs_scored_first_then_prescore_and_hides_applied(session: Session) -> None:
    unscored_low, unscored_high = _add(session, 11, 20), _add(session, 12, 90)
    scored, applied = _add(session, 13, 5), _add(session, 14, 95)
    _save(session, scored, gaps=[])
    mark_applied(session, applied, None, datetime.now(UTC))

    ids = [j.id for j in open_jobs(session, 1000)[0]]
    assert applied not in ids  # already applied: nothing left to do
    assert ids.index(scored) < ids.index(unscored_high) < ids.index(unscored_low)
    scored_only = [j.id for j in open_jobs(session, 1000, "scored")[0]]
    assert scored in scored_only
    assert unscored_high not in scored_only
    unscored_only = [j.id for j in open_jobs(session, 1000, "unscored")[0]]
    assert scored not in unscored_only
    assert unscored_high in unscored_only
