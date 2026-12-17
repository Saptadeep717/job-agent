from typing import Any

import httpx

from job_agent.models import JobSource
from job_agent.sources.importer import build_jobs, linkedin_job_id, parse_lines

GUEST_HTML = """
<h2 class="top-card-layout__title font-sans">SDE 1 - Backend</h2>
<a class="topcard__org-name-link topcard__flavor--black-link" href="#">Acme</a>
<span class="topcard__flavor topcard__flavor--bullet">Bengaluru, Karnataka, India</span>
<div class="show-more-less-html__markup relative"><p>Python and Node.js, 1-3 years</p></div>
"""


def test_parse_lines_formats_dedupe_and_tracking_params() -> None:
    text = """
    # comment
    https://www.linkedin.com/jobs/view/4502794916?trackingId=abc&refId=x
    https://www.linkedin.com/jobs/view/4502794916
    https://careers.example.com/j/1 | Backend Engineer | Example | Pune
    not-a-url
    """
    lines = parse_lines(text)
    assert [line.url for line in lines] == [
        "https://www.linkedin.com/jobs/view/4502794916",
        "https://careers.example.com/j/1",
    ]
    assert (lines[1].title, lines[1].company, lines[1].location) == (
        "Backend Engineer",
        "Example",
        "Pune",
    )


def test_linkedin_job_id_variants() -> None:
    assert linkedin_job_id("https://www.linkedin.com/jobs/view/4502794916") == "4502794916"
    assert linkedin_job_id("https://www.linkedin.com/comm/jobs/view/4502794916/") == "4502794916"
    assert (
        linkedin_job_id("https://in.linkedin.com/jobs/view/sde-1-at-acme-4502794916")
        == "4502794916"
    )
    assert linkedin_job_id("https://careers.example.com/1") is None


def _client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_linkedin_details_fill_missing_fields() -> None:
    client = _client(lambda req: httpx.Response(200, text=GUEST_HTML))
    [line] = parse_lines("https://www.linkedin.com/jobs/view/4502794916")
    result = build_jobs([line], JobSource.GMAIL_ALERT, client)
    [job] = result.jobs
    assert (job.title, job.company, job.location) == (
        "SDE 1 - Backend",
        "Acme",
        "Bengaluru, Karnataka, India",
    )
    assert job.description == "Python and Node.js, 1-3 years"
    assert job.source_job_id == "linkedin:4502794916"


def test_first_429_stops_further_linkedin_calls_but_keeps_email_details() -> None:
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(429)

    text = "\n".join(
        f"https://www.linkedin.com/jobs/view/45027949{i:02d} | SDE {i} | Acme | Pune"
        for i in range(3)
    )
    result = build_jobs(parse_lines(text), JobSource.GMAIL_ALERT, _client(handler))
    assert len(calls) == 1  # no hammering after a 429
    assert result.linkedin_blocked
    assert len(result.jobs) == 3
    assert all(j.description is None for j in result.jobs)


def test_link_without_details_and_no_network_is_skipped_with_reason() -> None:
    result = build_jobs(parse_lines("https://careers.example.com/1"), JobSource.MANUAL, None)
    assert result.jobs == []
    assert "needs title and company" in result.errors[0]
