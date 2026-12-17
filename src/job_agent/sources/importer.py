"""Import job links: from alert emails read during /hunt (A) or pasted by the user (D).

Line formats (one job per line, '#' comments ignored):
    https://www.linkedin.com/jobs/view/4502794916
    https://www.linkedin.com/jobs/view/4502794916 | SDE 1 | Acme | Bengaluru, India

Title/company/location from the email are used as-is. For LinkedIn links the description
is fetched once from the public job page if LinkedIn allows it; the first 429 stops further
LinkedIn requests for this import (no retries, no proxies - D-003).
"""

import hashlib
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from job_agent.models import Job, JobSource
from job_agent.sources.text import html_to_text

log = logging.getLogger(__name__)

_LINKEDIN_ID = re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?:[^/?#]*?-)?(\d{6,})")
_GUEST_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"
_TITLE = re.compile(r'class="top-card-layout__title[^"]*"[^>]*>(.*?)</', re.S)
_COMPANY = re.compile(r'class="topcard__org-name-link[^"]*"[^>]*>(.*?)</', re.S)
_LOCATION = re.compile(r'class="topcard__flavor topcard__flavor--bullet"[^>]*>(.*?)</', re.S)
_DESCRIPTION = re.compile(r'class="show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>', re.S)


@dataclass
class ImportLine:
    url: str
    title: str | None = None
    company: str | None = None
    location: str | None = None


@dataclass
class ImportResult:
    jobs: list[Job] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    linkedin_blocked: bool = False


def parse_lines(text: str) -> list[ImportLine]:
    lines: list[ImportLine] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() or None for p in line.split("|")]
        url = (parts[0] or "").split("?")[0] if "linkedin.com" in (parts[0] or "") else parts[0]
        if not url or not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        parts += [None] * (4 - len(parts))
        lines.append(ImportLine(url=url, title=parts[1], company=parts[2], location=parts[3]))
    return lines


def linkedin_job_id(url: str) -> str | None:
    m = _LINKEDIN_ID.search(url)
    return m.group(1) if m else None


def _source_job_id(line: ImportLine) -> str:
    li = linkedin_job_id(line.url)
    if li:
        return f"linkedin:{li}"  # stable across alert emails and pasted links
    host = urlparse(line.url).netloc.lower()
    return f"{host}:{hashlib.sha1(line.url.encode()).hexdigest()[:16]}"  # noqa: S324 (id, not security)


def _text(pattern: re.Pattern[str], html: str) -> str | None:
    m = pattern.search(html)
    if m is None:
        return None
    return html_to_text(m.group(1)).strip() or None


def _linkedin_details(client: httpx.Client, job_id: str) -> tuple[dict[str, str | None], int]:
    resp = client.get(_GUEST_URL.format(id=job_id))
    if resp.status_code != 200:
        return {}, resp.status_code
    html = resp.text
    return {
        "title": _text(_TITLE, html),
        "company": _text(_COMPANY, html),
        "location": _text(_LOCATION, html),
        "description": _text(_DESCRIPTION, html),
    }, 200


def build_jobs(
    lines: list[ImportLine], source: JobSource, client: httpx.Client | None
) -> ImportResult:
    """Turn import lines into Jobs. `client=None` skips all network enrichment."""
    result = ImportResult()
    for line in lines:
        details: dict[str, str | None] = {}
        li = linkedin_job_id(line.url)
        if li and client is not None and not result.linkedin_blocked:
            try:
                details, status = _linkedin_details(client, li)
            except httpx.HTTPError as exc:
                status = 0
                result.errors.append(f"linkedin {li}: {exc.__class__.__name__}")
            if status == 429:
                result.linkedin_blocked = True
                result.errors.append(
                    "linkedin: rate-limited (429); kept email details, no description"
                )
        title = line.title or details.get("title")
        company = line.company or details.get("company")
        if not title or not company:
            result.errors.append(
                f"skipped {line.url}: needs title and company "
                "(use 'url | title | company | location')"
            )
            continue
        try:
            result.jobs.append(
                Job(
                    source=source,
                    source_job_id=_source_job_id(line),
                    company=company,
                    title=title,
                    location=line.location or details.get("location"),
                    url=line.url,
                    apply_url=None,
                    description=details.get("description"),
                )
            )
        except ValueError as exc:
            result.errors.append(f"skipped {line.url}: {exc}")
    return result
