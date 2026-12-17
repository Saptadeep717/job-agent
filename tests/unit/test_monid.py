"""Monid source (D-025): parsing, link choice, cost cap, balance and retries — no network."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from job_agent.models import JobSource
from job_agent.sources import monid
from job_agent.sources.monid import (
    MonidBalanceError,
    best_links,
    build_queries,
    charged,
    fetch_google_jobs,
    link_rank,
    parse_job,
    parse_posted,
)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
SLEEPS: list[float] = []  # backoff waits requested (tests never really sleep)


def _item(i: int, **extra: Any) -> dict[str, Any]:
    return {
        "job_id": f"id-{i}",
        "title": f"Backend Engineer {i}",
        "company_name": "Acme",
        "location": "Bengaluru, Karnataka",
        "link": "https://www.google.com/search?q=x",
        "description": "Python, FastAPI",
        "posted": "3 days ago",
        "apply_options": [{"title": "LinkedIn", "link": f"https://in.linkedin.com/jobs/view/{i}"}],
        **extra,
    }


def _run(items: list[dict[str, Any]], next_page: bool = False, status: int = 200) -> dict[str, Any]:
    output: dict[str, Any] = {"jobs_results": items}
    if next_page:
        output["litescrape_pagination"] = {"next": {"queryParams": {"q": "x", "page": 2}}}
    return {
        "output": output,
        "providerResponse": {"httpStatus": status},
        "billing": {"reportedCost": {"value": 150, "unit": "MICRO_DOLLAR"}}
        if status == 200
        else {},
    }


class FakeClient:
    """Stands in for MonidClient.run; replays a list of responses or exceptions."""

    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.queries: list[dict[str, Any]] = []

    def run(self, query: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        self.queries.append(query)
        nxt = self.responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return 200, nxt


def _fetch(client: FakeClient, queries: int = 1, **kw: Any) -> monid.MonidFetch:
    qs = [{"q": f"term{i} jobs in Bengaluru"} for i in range(queries)]
    args = {"pages": 3, "max_cost": 0.02, "price": 0.00015, "now": NOW, "sleep": SLEEPS.append} | kw
    return fetch_google_jobs(client, qs, **args)  # type: ignore[arg-type]


# --- parsing -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "delta"),
    [
        ("5 hours ago", timedelta(hours=5)),
        ("3 days ago", timedelta(days=3)),
        ("1 month ago", timedelta(days=30)),
        ("2 weeks ago", timedelta(weeks=2)),
        ("30+ days ago", timedelta(days=30)),
    ],
)
def test_parse_posted(text: str, delta: timedelta) -> None:
    assert parse_posted(text, NOW) == NOW - delta


@pytest.mark.parametrize("text", [None, "", "Full-time", "yesterday"])
def test_parse_posted_unknown_is_none(text: str | None) -> None:
    assert parse_posted(text, NOW) is None


def test_link_rank_prefers_company_forms() -> None:
    assert link_rank("https://boards.greenhouse.io/acme/jobs/1") == 0
    assert link_rank("https://jobs.lever.co/acme/1") == 0
    assert link_rank("https://acme.wd5.myworkdayjobs.com/External/job/1") == 1
    assert link_rank("https://careers.acme.com/job/1", "Acme Technologies") == 1
    assert link_rank("https://jobs.thermofisher.com/1", "Thermo Fisher Scientific") == 1
    assert link_rank("https://www.instahyre.com/job-1") == 2
    assert link_rank("https://in.linkedin.com/jobs/view/1") == 3
    assert link_rank("https://www.shine.com/jobs/1") == 3


def test_best_links_picks_company_link_as_apply_url() -> None:
    options = [
        {"link": "https://in.linkedin.com/jobs/view/1"},
        {"link": "https://www.shine.com/jobs/1"},
        {"link": "https://jobs.ashbyhq.com/acme/1"},
    ]
    url, apply_url = best_links(options, "https://google.com")
    assert url == "https://in.linkedin.com/jobs/view/1"  # listing as Google gave it
    assert apply_url == "https://jobs.ashbyhq.com/acme/1"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.kitjob.in/job/123",
        "https://www.foundit.in/job/backend-123",
        "https://www.simplyhired.co.in/jobs/1",
        "https://careers.someoneelse.com/jobs/1",
    ],
)
def test_job_sites_are_not_mistaken_for_the_company(url: str) -> None:
    # Regression: any "/jobs/" path used to count as the company's own careers page.
    assert link_rank(url, "Acme") == 2
    assert best_links([{"link": url}], "https://g.co", "Acme")[1] is None


def test_best_links_no_company_link_means_no_apply_url() -> None:
    url, apply_url = best_links([{"link": "https://in.linkedin.com/jobs/view/1"}], "https://g.co")
    assert (url, apply_url) == ("https://in.linkedin.com/jobs/view/1", None)
    assert best_links([], "https://g.co/x") == ("https://g.co/x", None)


def test_parse_job_maps_fields() -> None:
    job = parse_job(
        _item(1, apply_options=[{"link": "https://boards.greenhouse.io/a/jobs/9"}]), NOW
    )
    assert job is not None
    assert job.source is JobSource.MONID
    assert job.source_job_id == "id-1"
    assert (job.company, job.location) == ("Acme", "Bengaluru, Karnataka")
    assert str(job.apply_url) == "https://boards.greenhouse.io/a/jobs/9"
    assert job.posted_at == NOW - timedelta(days=3)


@pytest.mark.parametrize("missing", ["job_id", "title", "company_name"])
def test_parse_job_skips_incomplete(missing: str) -> None:
    item = _item(1)
    del item[missing]
    assert parse_job(item, NOW) is None


def test_build_queries_uses_country_code() -> None:
    qs = build_queries(["sde 1", "backend engineer"], ["Bengaluru"], "India")
    assert qs == [
        {"q": "sde 1 jobs in Bengaluru", "hl": "en", "gl": "in"},
        {"q": "backend engineer jobs in Bengaluru", "hl": "en", "gl": "in"},
    ]
    assert "gl" not in build_queries(["x"], ["Y"], "Atlantis")[0]


def test_charged_reads_micro_dollars() -> None:
    assert charged(_run([])) == pytest.approx(0.00015)
    assert charged({}) == 0.0


# --- fetch loop ----------------------------------------------------------------------------


def test_fetch_follows_pages_and_dedupes() -> None:
    client = FakeClient([_run([_item(1), _item(2)], next_page=True), _run([_item(2), _item(3)])])
    out = _fetch(client)
    assert [j.source_job_id for j in out.jobs] == ["id-1", "id-2", "id-3"]
    assert out.calls == 2
    assert out.cost_usd == pytest.approx(0.0003)
    assert client.queries[1] == {"q": "x", "page": 2}  # next page from the response


def test_fetch_respects_page_limit() -> None:
    client = FakeClient([_run([_item(i)], next_page=True) for i in range(5)])
    assert _fetch(client, pages=2).calls == 2


def test_cost_cap_stops_before_overspending() -> None:
    client = FakeClient([_run([_item(i)], next_page=True) for i in range(10)])
    out = _fetch(client, queries=3, max_cost=0.00045)  # room for exactly 3 calls
    assert out.calls == 3
    assert out.cost_usd <= 0.00045 + 1e-12
    assert out.stopped is not None
    assert "cost cap" in out.stopped


def test_empty_balance_stops_and_keeps_jobs() -> None:
    client = FakeClient([_run([_item(1)]), MonidBalanceError("Monid balance is empty")])
    out = _fetch(client, queries=2)
    assert [j.source_job_id for j in out.jobs] == ["id-1"]
    assert out.stopped == "Monid balance is empty"


def test_provider_error_is_retried_once() -> None:
    client = FakeClient([_run([], status=503), _run([_item(1)])])
    out = _fetch(client)
    assert [j.source_job_id for j in out.jobs] == ["id-1"]
    assert out.calls == 2
    assert out.cost_usd == pytest.approx(0.00015)  # the failed run was not billed
    assert out.errors == []
    assert SLEEPS  # waited (with backoff) before retrying


def test_provider_error_twice_skips_search_and_continues() -> None:
    client = FakeClient([_run([], status=503), _run([], status=503), _run([_item(7)])])
    out = _fetch(client, queries=2)
    assert [j.source_job_id for j in out.jobs] == ["id-7"]
    assert len(out.errors) == 1
    assert "503" in out.errors[0]
