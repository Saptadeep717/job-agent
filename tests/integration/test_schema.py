"""Schema constraints, checked against a real PostgreSQL (docker compose up -d db).

Each test runs inside a transaction that is rolled back, so the database is left unchanged.
Requires migrations applied: uv run alembic upgrade head
"""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from job_agent.db import make_engine
from job_agent.models import ApplicationStatus, JobSource, MatchLevel
from job_agent.tracker import Application, Company, Evaluation, Job, JobSighting

pytestmark = pytest.mark.integration


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine()
    with engine.connect() as conn:
        trans = conn.begin()
        s = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield s
        finally:
            s.close()
            trans.rollback()


def _job(session: Session, key: str = "example|swe-i|bengaluru") -> Job:
    company = Company(name="Example Co", normalized_name=f"example-{key}")
    job = Job(company=company, dedupe_key=key, title="SWE I", url="https://example.com/j/1")
    session.add(job)
    session.flush()
    return job


def test_job_with_sightings_evaluation_and_application(session: Session) -> None:
    job = _job(session)
    job.sightings.append(
        JobSighting(source=JobSource.GREENHOUSE, source_job_id="7001", url="https://x/7001")
    )
    job.evaluations.append(
        Evaluation(score=86, match_level=MatchLevel.STRONG, evaluator="test", gaps=["go"])
    )
    job.application = Application(status=ApplicationStatus.RESUME_TAILORED)
    session.flush()
    session.refresh(job)
    assert job.evaluations[0].gaps == ["go"]
    assert job.application is not None
    assert job.application.status is ApplicationStatus.RESUME_TAILORED


def test_duplicate_dedupe_key_rejected(session: Session) -> None:
    _job(session, key="dup")
    company = Company(name="Other", normalized_name="other-dup")
    session.add(Job(company=company, dedupe_key="dup", title="T", url="https://x"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_same_source_posting_cannot_be_recorded_twice(session: Session) -> None:
    job = _job(session)
    job.sightings.append(JobSighting(source=JobSource.LEVER, source_job_id="a1", url="https://x"))
    session.flush()
    job.sightings.append(JobSighting(source=JobSource.LEVER, source_job_id="a1", url="https://y"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_score_out_of_range_rejected(session: Session) -> None:
    job = _job(session)
    job.evaluations.append(Evaluation(score=101, match_level=MatchLevel.STRONG, evaluator="t"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_applied_requires_timestamp(session: Session) -> None:
    job = _job(session)
    job.application = Application(status=ApplicationStatus.APPLIED)
    with pytest.raises(IntegrityError):
        session.flush()


def test_applied_with_timestamp_ok(session: Session) -> None:
    job = _job(session)
    job.application = Application(status=ApplicationStatus.APPLIED, applied_at=datetime.now(UTC))
    session.flush()


def test_one_application_per_job(session: Session) -> None:
    job = _job(session)
    session.add(Application(job_id=job.id))
    session.flush()
    session.add(Application(job_id=job.id))
    with pytest.raises(IntegrityError):
        session.flush()


def test_invalid_status_rejected_by_database(session: Session) -> None:
    """The DB itself enforces enum values (not only the ORM)."""
    from sqlalchemy import text

    job = _job(session)
    with pytest.raises(IntegrityError):
        session.execute(
            text("INSERT INTO applications (job_id, status) VALUES (:j, 'hacked')"),
            {"j": job.id},
        )
