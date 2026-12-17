"""Parsers for each source, using synthetic payloads shaped like the real API responses."""

import math
from datetime import UTC, date, datetime
from typing import Any

import pytest

from job_agent.models import JobSource
from job_agent.sources.ats import parse_ashby, parse_greenhouse, parse_lever
from job_agent.sources.jobspy_source import rows_to_jobs
from job_agent.sources.text import html_to_text


def test_html_to_text_handles_escaped_html_and_lists() -> None:
    raw = (
        "&lt;div&gt;&lt;strong&gt;About&lt;/strong&gt;&lt;/div&gt;"
        "&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;li&gt;Go&amp;nbsp;&lt;/li&gt;&lt;/ul&gt;"
    )
    assert html_to_text(raw, escaped=True) == "About\n\n- Python\n- Go"
    assert html_to_text(None) == ""


def test_greenhouse() -> None:
    payload = {
        "jobs": [
            {
                "id": 4970739101,
                "title": " Software Engineer I ",
                "location": {"name": "Bengaluru, India"},
                "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/4970739101",
                "first_published": "2026-12-15T03:49:28-04:00",
                "updated_at": "2026-12-16T11:10:34-05:00",
                "content": "&lt;p&gt;Build APIs in &lt;b&gt;Python&lt;/b&gt;&lt;/p&gt;",
            },
            {"id": 2, "title": "Broken", "absolute_url": "not a url"},  # skipped, not fatal
        ]
    }
    [job] = parse_greenhouse("Acme", payload)
    assert job.source is JobSource.GREENHOUSE
    assert job.source_job_id == "4970739101"
    assert job.title == "Software Engineer I"
    assert job.location == "Bengaluru, India"
    assert str(job.apply_url) == str(job.url)
    assert job.posted_at is not None
    assert job.posted_at.day == 15  # first_published preferred
    assert job.description == "Build APIs in Python"


def test_lever_combines_description_sections_and_locations() -> None:
    payload = [
        {
            "id": "7d9af9b5",
            "text": "Backend Engineer",
            "categories": {"location": "Bangalore", "allLocations": ["Bangalore", "Pune"]},
            "hostedUrl": "https://jobs.lever.co/acme/7d9af9b5",
            "applyUrl": "https://jobs.lever.co/acme/7d9af9b5/apply",
            "createdAt": 1765843200000,
            "descriptionPlain": "Intro",
            "lists": [{"text": "Requirements", "content": "<li>2+ years Node.js</li>"}],
            "additionalPlain": "Perks",
        }
    ]
    [job] = parse_lever("Acme", payload)
    assert job.location == "Bangalore; Pune"
    assert str(job.apply_url).endswith("/apply")
    assert job.posted_at == datetime.fromtimestamp(1765843200, tz=UTC)
    assert job.description is not None
    assert "Requirements" in job.description
    assert "2+ years Node.js" in job.description


def test_ashby_skips_unlisted_and_marks_remote() -> None:
    payload = {
        "jobs": [
            {
                "id": "c0406fe0",
                "title": "AI Engineer",
                "location": "Bengaluru",
                "secondaryLocations": [{"location": "Hyderabad"}],
                "isRemote": True,
                "isListed": True,
                "jobUrl": "https://jobs.ashbyhq.com/acme/c0406fe0",
                "applyUrl": "https://jobs.ashbyhq.com/acme/c0406fe0/application",
                "publishedAt": "2026-12-10T11:46:39.214+00:00",
                "descriptionPlain": "LLM agents",
            },
            {"id": "hidden", "title": "Hidden", "isListed": False, "jobUrl": "https://x.y/z"},
        ]
    }
    [job] = parse_ashby("Acme", payload)
    assert job.location == "Bengaluru; Hyderabad; Remote"
    assert job.description == "LLM agents"


def test_jobspy_rows_map_sites_and_clean_nan() -> None:
    rows: list[dict[str, Any]] = [
        {
            "site": "linkedin",
            "id": "li-123",
            "job_url": "https://www.linkedin.com/jobs/view/123",
            "job_url_direct": math.nan,
            "company": "Acme",
            "title": "SDE 1",
            "location": "Bengaluru, Karnataka, India",
            "date_posted": date(2026, 12, 16),
            "description": math.nan,
        },
        {"site": "glassdoor", "id": "x", "job_url": "https://g.com/x", "title": "T"},  # unsupported
        {"site": "naukri", "id": "n1", "job_url": None, "title": "T"},  # no URL
    ]
    [job] = rows_to_jobs(rows)
    assert job.source is JobSource.LINKEDIN
    assert job.apply_url is None
    assert job.description is None
    assert job.posted_at == datetime(2026, 12, 16, tzinfo=UTC)


class _FakeDF:
    def __init__(self, rows: list[dict[str, Any]], errors: dict[str, str]) -> None:
        self._rows = rows
        self.attrs = {"errors": errors}

    def to_dict(self, orient: str) -> list[dict[str, Any]]:
        assert orient == "records"
        return self._rows


def test_linkedin_runs_separately_and_stops_after_two_429s() -> None:
    from job_agent.profile import JobSpySearch
    from job_agent.sources.jobspy_source import fetch_jobspy

    calls: list[tuple[tuple[str, ...], str]] = []
    pauses: list[float] = []

    def fake_scraper(**kw: Any) -> _FakeDF:
        sites = tuple(kw["site_name"])
        calls.append((sites, kw["search_term"]))
        if sites == ("linkedin",):
            return _FakeDF([], {"linkedin": "response status code 429"})
        row = {
            "site": "naukri",
            "id": kw["search_term"],
            "job_url": "https://n.com/1",
            "title": "SDE",
        }
        return _FakeDF([row], {})

    search = JobSpySearch(search_terms=["a", "b", "c"], sites=["linkedin", "naukri"])
    jobs, errors = fetch_jobspy(search, scraper=fake_scraper, sleep=pauses.append)

    assert [c for c in calls if c[0] == ("naukri",)] == [(("naukri",), t) for t in "abc"]
    assert [c for c in calls if c[0] == ("linkedin",)] == [
        (("linkedin",), "a"),
        (("linkedin",), "b"),
    ]
    assert len(jobs) == 3
    assert errors[-1] == "jobspy linkedin: rate-limited twice in a row, skipped for today"
    assert 75.0 in pauses


def test_html_to_text_drops_style_and_script() -> None:
    # Regression: CSS from <style> (and <script> code) leaked into descriptions.
    from job_agent.sources.text import html_to_text

    raw = (
        "<html><head><title>Resume</title><style>h1 { color: red; }</style></head>"
        "<body><h1>Backend Engineer</h1><script>track()</script>"
        "<p>Python, FastAPI</p></body></html>"
    )
    text = html_to_text(raw)
    assert "color" not in text
    assert "track()" not in text
    assert "Resume" not in text
    assert "Backend Engineer" in text
    assert "Python, FastAPI" in text


def test_only_boards_that_listed_jobs_count_as_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    # D-033: an empty or failed board answer must never close jobs.
    from job_agent.config import get_settings
    from job_agent.models import Job, JobSource
    from job_agent.pipeline import discover
    from job_agent.sources.ats import CompanyBoard, SourceError

    def fake_fetch(_client: object, board: CompanyBoard) -> list[Job]:
        if board.name == "Down":
            raise SourceError("greenhouse:down: HTTP 503")
        if board.name == "Empty":
            return []
        return [
            Job(source=JobSource.GREENHOUSE, source_job_id="1", company=board.name,
                title="Backend Engineer", url="https://boards.greenhouse.io/ok/jobs/1")
        ]  # fmt: skip

    monkeypatch.setattr(discover, "fetch_board", fake_fetch)
    boards = [
        CompanyBoard(name=n, ats="greenhouse", token=n.lower()) for n in ("Ok", "Empty", "Down")
    ]
    result = discover.DiscoveryResult()
    jobs = discover._fetch_ats(boards, get_settings(), result)
    assert len(jobs) == 1
    assert result.complete_boards == {"Ok"}
    assert (result.boards_ok, result.boards_failed) == (2, 1)
