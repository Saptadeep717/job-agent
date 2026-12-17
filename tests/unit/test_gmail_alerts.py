"""Gmail job alerts (D-031): parsing alert emails and reading them via the API (no network)."""

import base64
import json
from pathlib import Path

import httpx

from job_agent.sources.gmail_alerts import (
    LINKEDIN_QUERY,
    NAUKRI_QUERY,
    alert_queries,
    extract_jobs,
    list_accounts,
    logout,
    read_alerts,
)

LINKEDIN_ALERT = """
<html><head><style>.x{color:red}</style></head><body>
<p>Your job alert for backend engineer in Bengaluru</p>
<a href="https://www.linkedin.com/comm/jobs/view/4502794916/?trackingId=abc&refId=x">
  <img src="logo.png"></a>
<a href="https://www.linkedin.com/comm/jobs/view/4502794916/?trackingId=abc">Backend Engineer</a>
<p>Acme Labs · Bengaluru, Karnataka, India</p>
<a href="https://www.linkedin.com/comm/jobs/view/4502794916/?trackingId=abc">View job</a>
<a href="https://www.linkedin.com/comm/jobs/view/4511111111/?trackingId=def">SDE 1 (Python)</a>
<p>Zeta · Remote</p>
<a href="https://www.linkedin.com/comm/jobs/search/?keywords=backend">See all jobs</a>
<a href="https://www.linkedin.com/comm/psettings/job-alerts">Unsubscribe</a>
</body></html>
"""

NAUKRI_ALERT = """
<html><body>
<a href="https://www.naukri.com/job-listings-backend-developer-foo-bengaluru-2-to-4-years-1112?src=alert">
Backend Developer</a>
<div>Foo Technologies</div><div>Bengaluru</div>
<a href="https://www.naukri.com/mnjuser/recommendedjobs">View all jobs</a>
</body></html>
"""


def test_linkedin_alert_links_titles_company_location() -> None:
    lines = extract_jobs(LINKEDIN_ALERT)
    assert [(x.url, x.title, x.company, x.location) for x in lines] == [
        ("https://www.linkedin.com/jobs/view/4502794916", "Backend Engineer", "Acme Labs",
         "Bengaluru, Karnataka, India"),
        ("https://www.linkedin.com/jobs/view/4511111111", "SDE 1 (Python)", "Zeta", "Remote"),
    ]  # fmt: skip


def test_naukri_alert() -> None:
    lines = extract_jobs(NAUKRI_ALERT)
    assert len(lines) == 1
    assert lines[0].url.startswith("https://www.naukri.com/job-listings-backend-developer")
    assert "?" not in lines[0].url  # tracking parameters dropped
    assert (lines[0].title, lines[0].company, lines[0].location) == (
        "Backend Developer",
        "Foo Technologies",
        "Bengaluru",
    )


def test_queries_follow_the_profile() -> None:
    assert alert_queries(["indeed"]) == [LINKEDIN_QUERY]
    assert alert_queries(["naukri", "indeed"]) == [LINKEDIN_QUERY, NAUKRI_QUERY]


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def test_read_alerts_searches_reads_and_dedupes() -> None:
    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/messages"):
            seen_queries.append(request.url.params["q"])
            return httpx.Response(200, json={"messages": [{"id": "m1"}, {"id": "m2"}]})
        payload = {  # multipart email with the HTML part nested
            "mimeType": "multipart/alternative",
            "parts": [
                {"mimeType": "text/plain", "body": {"data": _b64("plain text")}},
                {"mimeType": "text/html", "body": {"data": _b64(LINKEDIN_ALERT)}},
            ],
        }
        return httpx.Response(
            200, json={"id": request.url.path.rsplit("/", 1)[-1], "payload": payload}
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = read_alerts(client, "me@example.com", [LINKEDIN_QUERY], days=3)
    assert seen_queries == [f"{LINKEDIN_QUERY} newer_than:3d"]
    assert out.emails == 2
    assert [x.url for x in out.lines] == [  # same jobs in both emails: kept once
        "https://www.linkedin.com/jobs/view/4502794916",
        "https://www.linkedin.com/jobs/view/4511111111",
    ]


def test_accounts_are_one_token_file_each(tmp_path: Path) -> None:
    (tmp_path / "token-me@example.com.json").write_text(json.dumps({"token": "x"}))
    (tmp_path / "token-friend@example.com.json").write_text(json.dumps({"token": "y"}))
    assert list_accounts(tmp_path) == ["friend@example.com", "me@example.com"]
    assert logout(tmp_path, "friend@example.com")
    assert list_accounts(tmp_path) == ["me@example.com"]
    assert list_accounts(tmp_path / "missing") == []
