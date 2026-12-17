"""Upsert + dedupe against a real PostgreSQL (rolled back after each test)."""

from collections.abc import Iterator

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_agent.db import make_engine
from job_agent.models import Job as JobIn
from job_agent.models import JobSource
from job_agent.pipeline.filters import FilterResult
from job_agent.profile import Location
from job_agent.tracker.models import Job, JobSighting
from job_agent.tracker.repository import Candidate, JobRepository

pytestmark = pytest.mark.integration
LOCS = [Location(name="Bengaluru", aliases=["Bangalore"])]


def _c(job: JobIn, score: int = 50) -> Candidate:
    return Candidate(job, FilterResult(passed=True, stack_tags=["python"]), score)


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


def _linkedin() -> JobIn:
    return JobIn(
        source=JobSource.LINKEDIN,
        source_job_id="li-1",
        company="Zzq Test Technologies",
        title="SDE-1 (Backend)",
        location="Bangalore, Karnataka",
        url="https://www.linkedin.com/jobs/view/1",
    )


def _greenhouse() -> JobIn:
    return JobIn(
        source=JobSource.GREENHOUSE,
        source_job_id="gh-1",
        company="Zzq Test",
        title="Software Development Engineer I",
        location="Bengaluru",
        url="https://boards.greenhouse.io/zzq/jobs/1",
        apply_url="https://boards.greenhouse.io/zzq/jobs/1",
        description="Full description from the official board",
    )


def _count(session: Session, model: type[Job] | type[JobSighting]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_cross_source_dedupe_prefers_official_link(session: Session) -> None:
    jobs_before, sightings_before = _count(session, Job), _count(session, JobSighting)
    repo = JobRepository(session, LOCS)
    first = repo.upsert([_c(_linkedin())])
    second = repo.upsert([_c(_greenhouse(), 70)])
    assert (first.new_jobs, second.new_jobs, second.new_sightings) == (1, 0, 1)
    assert _count(session, Job) == jobs_before + 1
    assert _count(session, JobSighting) == sightings_before + 2

    job = session.scalar(select(Job).where(Job.dedupe_key == "zzq test|sde 1|bengaluru"))
    assert job is not None
    assert job.apply_url == "https://boards.greenhouse.io/zzq/jobs/1"
    assert job.description == "Full description from the official board"
    assert job.prescore == 70  # best score across sources
    assert job.stack_tags == ["python"]


def test_rerun_is_idempotent(session: Session) -> None:
    repo = JobRepository(session, LOCS)
    repo.upsert([_c(_linkedin()), _c(_greenhouse())])
    again = repo.upsert([_c(_linkedin()), _c(_greenhouse())])
    assert (again.new_jobs, again.new_sightings, again.seen_again) == (0, 0, 2)


def test_duplicate_within_one_batch(session: Session) -> None:
    stats = JobRepository(session, LOCS).upsert([_c(_linkedin()), _c(_linkedin())])
    assert (stats.new_jobs, stats.seen_again) == (1, 1)


def test_very_long_title_and_location_are_saved(session: Session) -> None:
    """Regression: a real Lever posting listed 17 cities (>300 chars) and aborted the run."""
    cities = "; ".join(f"City{i}, State{i}" for i in range(40))
    item = JobIn(
        source=JobSource.LEVER,
        source_job_id="lv-long",
        company="Zzq Long",
        title="Associate " + "x" * 400,
        location=cities,
        url="https://jobs.lever.co/zzq/long",
    )
    stats = JobRepository(session, LOCS).upsert([_c(item)])
    assert stats.new_jobs == 1


# --- Monid (D-025) ---------------------------------------------------------------------------


def _monid(apply_url: str | None = None) -> JobIn:
    return JobIn(
        source=JobSource.MONID,
        source_job_id="g-1",
        company="Zzq Test.com",
        title="Zzq Test - SDE-1 (Backend) - Bangalore",
        location="Bengaluru, Karnataka",
        url="https://www.shine.com/jobs/1",
        apply_url=apply_url,
    )


def test_monid_duplicate_merges_and_fills_missing_apply_link(session: Session) -> None:
    repo = JobRepository(session, LOCS)
    first = repo.upsert([_c(_linkedin())])
    second = repo.upsert([_c(_monid("https://careers.zzq.example/jobs/1"))])
    assert (first.new_jobs, second.new_jobs, second.new_sightings) == (1, 0, 1)
    assert second.new_job_ids == []
    job = session.get(Job, first.new_job_ids[0])
    assert job is not None
    assert job.apply_url == "https://careers.zzq.example/jobs/1"
    assert {s.source for s in job.sightings} == {JobSource.LINKEDIN, JobSource.MONID}


def test_monid_does_not_replace_an_official_link(session: Session) -> None:
    repo = JobRepository(session, LOCS)
    repo.upsert([_c(_greenhouse())])
    repo.upsert([_c(_monid("https://careers.zzq.example/jobs/1"))])
    job = session.scalar(select(Job).where(Job.dedupe_key == "zzq test|sde 1|bengaluru"))
    assert job is not None
    assert job.apply_url == "https://boards.greenhouse.io/zzq/jobs/1"


def test_rekey_updates_old_keys_and_reports_conflicts(session: Session) -> None:
    repo = JobRepository(session, LOCS)
    a = repo.upsert([_c(_linkedin())]).new_job_ids[0]
    b = repo.upsert(
        [
            _c(
                _greenhouse().model_copy(
                    update={"title": "Backend Engineer", "source_job_id": "gh-2"}
                )
            )
        ]
    ).new_job_ids[0]
    job_a, job_b = session.get(Job, a), session.get(Job, b)
    assert job_a is not None
    assert job_b is not None
    job_a.dedupe_key = "old-style key a"  # as written by older normalisation rules
    job_b.dedupe_key = "zzq test|sde 1|bengaluru"  # now collides with what job a should get
    session.flush()
    changed, conflicts = repo.rekey()
    assert any(f"job {a} looks like job {b}" in c for c in conflicts)
    assert job_a.dedupe_key == "old-style key a"  # conflict left for the user
    assert job_b.dedupe_key == "zzq test|backend engineer|bengaluru"
    assert changed >= 1


# --- closed postings (D-033) -------------------------------------------------------------------


def _board_job(n: int) -> JobIn:
    return JobIn(
        source=JobSource.GREENHOUSE,
        source_job_id=f"close-{n}",
        company="Closeco",
        title=f"Backend Engineer {n}",
        location="Bengaluru",
        url=f"https://boards.greenhouse.io/closeco/jobs/{n}",
    )


def test_jobs_gone_from_a_complete_board_are_closed_and_reopen(session: Session) -> None:
    repo = JobRepository(session, LOCS)
    ids = repo.upsert([_c(_board_job(1)), _c(_board_job(2))]).new_job_ids
    still_listed = {(JobSource.GREENHOUSE, "close-1")}

    assert repo.close_missing(set(), still_listed) == 0  # no complete board: never close
    assert repo.close_missing({"Other Co"}, still_listed) == 0  # another company's board
    assert repo.close_missing({"Closeco"}, still_listed) == 1  # job 2 is gone
    open_job, gone = session.get(Job, ids[0]), session.get(Job, ids[1])
    assert open_job is not None
    assert gone is not None
    assert open_job.is_active
    assert open_job.closed_at is None
    assert not gone.is_active
    assert gone.closed_at is not None

    repo.upsert([_c(_board_job(2))])  # listed again later: reopened
    assert gone.is_active
    assert gone.closed_at is None


def test_jobs_only_seen_on_search_sites_are_never_closed(session: Session) -> None:
    repo = JobRepository(session, LOCS)
    naukri = _linkedin().model_copy(
        update={"source": JobSource.NAUKRI, "source_job_id": "nk-close", "company": "Closeco"}
    )
    (job_id,) = repo.upsert([_c(naukri)]).new_job_ids
    assert repo.close_missing({"Closeco"}, set()) == 0  # no board posting to check
    job = session.get(Job, job_id)
    assert job is not None
    assert job.is_active
