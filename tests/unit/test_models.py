import pytest
from pydantic import ValidationError

from job_agent.models import Job, JobSource


def test_job_accepts_minimal_valid_posting() -> None:
    job = Job(
        source=JobSource.GREENHOUSE,
        source_job_id="7001234",
        company="Example Co",
        title="Software Engineer I",
        url="https://boards.greenhouse.io/example/jobs/7001234",
    )
    assert job.apply_url is None
    assert job.source is JobSource.GREENHOUSE


@pytest.mark.parametrize("field", ["source_job_id", "company", "title"])
def test_job_rejects_empty_required_text(field: str) -> None:
    data = {
        "source": "lever",
        "source_job_id": "abc",
        "company": "Example Co",
        "title": "Backend Engineer",
        "url": "https://jobs.lever.co/example/abc",
    }
    data[field] = ""
    with pytest.raises(ValidationError):
        Job.model_validate(data)


def test_job_rejects_invalid_url() -> None:
    with pytest.raises(ValidationError):
        Job.model_validate(
            {
                "source": "lever",
                "source_job_id": "1",
                "company": "C",
                "title": "T",
                "url": "not-a-url",
            }
        )
