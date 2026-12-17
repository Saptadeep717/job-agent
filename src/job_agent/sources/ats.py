"""Public ATS job boards: Greenhouse, Lever, Ashby (no auth, official JSON APIs).

Field names were taken from live responses (2026-12-17), not from memory.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from job_agent.models import Job, JobSource
from job_agent.sources.http import get_json
from job_agent.sources.text import html_to_text

log = logging.getLogger(__name__)

AtsName = Literal["greenhouse", "lever", "ashby"]


class SourceError(Exception):
    """A source could not be fetched or parsed; callers skip it and record the error."""


class CompanyBoard(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")
    name: str
    ats: AtsName
    token: str


def load_boards(path: Path) -> list[CompanyBoard]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [CompanyBoard.model_validate(c) for c in data.get("companies", [])]


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _build(fields: dict[str, Any]) -> Job | None:
    try:
        return Job.model_validate(fields)
    except ValidationError as exc:
        log.warning(
            "posting_skipped",
            extra={"company": fields.get("company"), "error": str(exc)[:200]},
        )
        return None


def parse_greenhouse(company: str, payload: dict[str, Any]) -> list[Job]:
    jobs = []
    for j in payload.get("jobs") or []:
        url = j.get("absolute_url")
        job = _build(
            {
                "source": JobSource.GREENHOUSE,
                "source_job_id": str(j.get("id", "")),
                "company": company,
                "title": (j.get("title") or "").strip(),
                "location": ((j.get("location") or {}).get("name") or None),
                "url": url,
                "apply_url": url,
                "posted_at": _ts(j.get("first_published")) or _ts(j.get("updated_at")),
                "description": html_to_text(j.get("content"), escaped=True) or None,
            }
        )
        if job:
            jobs.append(job)
    return jobs


def parse_lever(company: str, payload: list[dict[str, Any]]) -> list[Job]:
    jobs = []
    for j in payload or []:
        cats = j.get("categories") or {}
        locations = cats.get("allLocations") or [cats.get("location")]
        sections = [j.get("descriptionPlain") or ""]
        for section in j.get("lists") or []:
            sections.append(f"{section.get('text', '')}\n{html_to_text(section.get('content'))}")
        sections.append(j.get("additionalPlain") or "")
        created_ms = j.get("createdAt")
        job = _build(
            {
                "source": JobSource.LEVER,
                "source_job_id": str(j.get("id", "")),
                "company": company,
                "title": (j.get("text") or "").strip(),
                "location": "; ".join(loc for loc in locations if loc) or None,
                "url": j.get("hostedUrl"),
                "apply_url": j.get("applyUrl") or j.get("hostedUrl"),
                "posted_at": (
                    datetime.fromtimestamp(created_ms / 1000, tz=UTC)
                    if isinstance(created_ms, int | float)
                    else None
                ),
                "description": "\n\n".join(s.strip() for s in sections if s.strip()) or None,
            }
        )
        if job:
            jobs.append(job)
    return jobs


def parse_ashby(company: str, payload: dict[str, Any]) -> list[Job]:
    jobs = []
    for j in payload.get("jobs") or []:
        if j.get("isListed") is False:
            continue
        locations = [j.get("location")] + [
            s.get("location") for s in j.get("secondaryLocations") or []
        ]
        if j.get("isRemote"):
            locations.append("Remote")
        job = _build(
            {
                "source": JobSource.ASHBY,
                "source_job_id": str(j.get("id", "")),
                "company": company,
                "title": (j.get("title") or "").strip(),
                "location": "; ".join(loc for loc in locations if loc) or None,
                "url": j.get("jobUrl"),
                "apply_url": j.get("applyUrl") or j.get("jobUrl"),
                "posted_at": _ts(j.get("publishedAt")),
                "description": j.get("descriptionPlain") or None,
            }
        )
        if job:
            jobs.append(job)
    return jobs


_ENDPOINTS: dict[AtsName, tuple[str, dict[str, str]]] = {
    "greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{token}/jobs", {"content": "true"}),
    "lever": ("https://api.lever.co/v0/postings/{token}", {"mode": "json"}),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{token}", {}),
}
_PARSERS: dict[AtsName, Callable[[str, Any], list[Job]]] = {
    "greenhouse": parse_greenhouse,
    "lever": parse_lever,
    "ashby": parse_ashby,
}


def fetch_board(
    client: httpx.Client, board: CompanyBoard, sleep: Callable[[float], None] = time.sleep
) -> list[Job]:
    """One board's open jobs; temporary failures (429/5xx/timeouts) are retried with backoff."""
    url, params = _ENDPOINTS[board.ats]
    try:
        payload = get_json(client, url.format(token=board.token), params, sleep=sleep)
    except (httpx.HTTPError, ValueError) as exc:
        raise SourceError(f"{board.ats}:{board.token}: {exc.__class__.__name__}: {exc}") from exc
    return _PARSERS[board.ats](board.name, payload)
