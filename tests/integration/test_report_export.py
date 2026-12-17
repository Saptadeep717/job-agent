"""report + export against a real PostgreSQL (rolled back after each test)."""

import csv
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from job_agent.db import make_engine
from job_agent.facts import Facts
from job_agent.models import Job as JobIn
from job_agent.models import JobSource, MatchLevel
from job_agent.pipeline.filters import FilterResult
from job_agent.profile import Location, load_profile
from job_agent.tracker.queries import mark_applied, pending_jobs, save_evaluation
from job_agent.tracker.report import EXPORT_COLUMNS, build_report, export_csv, render_markdown
from job_agent.tracker.repository import Candidate, JobRepository

pytestmark = pytest.mark.integration
PROFILE = load_profile(Path(__file__).parents[2] / "config" / "profile.example.yaml")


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


def _scored_job(session: Session, n: int, score: int, level: MatchLevel) -> int:
    item = JobIn(
        source=JobSource.LEVER,
        source_job_id=f"rp-{n}",
        company=f"Report Co {n}",
        title=f"Backend Engineer R{n}",
        location="Bengaluru",
        url=f"https://jobs.lever.co/rc/{n}",
        description="Python",
    )
    JobRepository(session, [Location(name="Bengaluru")]).upsert(
        [Candidate(item, FilterResult(passed=True, stack_tags=["python"]), 60)]
    )
    job_id = next(j.id for j in pending_jobs(session, 2000) if j.title == item.title)
    save_evaluation(
        session,
        job_id,
        score=score,
        level=level,
        breakdown={"stack": 20, "must_haves": 20, "experience": 20, "role": 20, "location": 10},
        must_haves_met=["python"],
        gaps=["kubernetes"],
        blockers=[],
        dominant_stack="python",
        reasoning="report test",
    )
    return job_id


def test_report_counts_and_top_excludes_applied(session: Session) -> None:
    best = _scored_job(session, 1, 90, MatchLevel.STRONG)
    applied = _scored_job(session, 2, 95, MatchLevel.STRONG)
    mark_applied(session, applied, "REF-1", datetime.now(UTC))

    rep = build_report(session, PROFILE, Facts(), hours=24)
    assert rep.levels["strong"] >= 2
    assert rep.applied_in_period >= 1
    assert len(rep.top) <= 5
    # Check the whole ranking (real jobs in the dev database may outrank the test jobs).
    from job_agent.tracker.report import _top_unapplied

    ranked = [t.job_id for t in _top_unapplied(session, PROFILE, limit=10_000)]
    assert best in ranked
    assert applied not in ranked  # already submitted

    text = render_markdown(rep, 24, date(2026, 12, 18))
    assert "Top opportunities" in text
    assert "Fill in private/facts.yaml" in text  # empty facts -> blockers listed


def test_export_has_spec_columns(session: Session, tmp_path: Path) -> None:
    job_id = _scored_job(session, 3, 70, MatchLevel.GOOD)
    out = tmp_path / "tracker.csv"
    assert export_csv(session, out) >= 1
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert list(rows[0].keys()) == EXPORT_COLUMNS
    row = next(r for r in rows if r["job_id"] == str(job_id))
    assert (row["score"], row["match_level"], row["technologies"]) == ("70", "good", "python")
    assert row["status"] == "evaluated"
    assert row["sources"]  # which sites the job was seen on (e.g. "ashby, monid")


def test_export_dates_use_the_local_timezone(session: Session) -> None:
    from datetime import UTC, date, datetime
    from zoneinfo import ZoneInfo

    from job_agent.tracker.models import Job
    from job_agent.tracker.report import export_rows

    job_id = _scored_job(session, 9, 60, MatchLevel.POSSIBLE)
    job = session.get(Job, job_id)
    assert job is not None
    job.created_at = datetime(2026, 12, 17, 20, 0, tzinfo=UTC)  # 01:30 on 18 Dec in India
    session.flush()
    row = next(r for r in export_rows(session, ZoneInfo("Asia/Kolkata")) if r["job_id"] == job_id)
    assert row["date_discovered"] == date(2026, 12, 18)


def test_scoring_alone_is_not_prepared(session: Session) -> None:
    # Regression: scoring creates an "evaluated" application row; that is not a prepared resume.
    from job_agent.tracker.report import export_rows

    job_id = _scored_job(session, 10, 72, MatchLevel.GOOD)
    row = next(r for r in export_rows(session) if r["job_id"] == job_id)
    assert row["status"] == "evaluated"
    assert row["prepared_on"] is None
