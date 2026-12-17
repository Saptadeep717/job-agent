"""LinkedIn / Naukri / Indeed via JobSpy — logged out, low volume (D-003).

Descriptions are NOT fetched here (that would add one request per job and invite rate limits);
the enrich stage fetches them only for jobs that pass the cheap title/location filters.
"""

import logging
import math
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from job_agent.models import Job, JobSource
from job_agent.profile import JobSpySearch

log = logging.getLogger(__name__)

_SITE_TO_SOURCE = {
    "linkedin": JobSource.LINKEDIN,
    "naukri": JobSource.NAUKRI,
    "indeed": JobSource.INDEED,
}
PAUSE_BETWEEN_SEARCHES_S = 4.0
LINKEDIN_PAUSE_S = 75.0  # LinkedIn's 429 window is about a minute


def _clean(value: Any) -> Any:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, str):
        return value.strip() or None
    return value


def _posted(value: Any) -> datetime | None:
    value = _clean(value)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    return None


def rows_to_jobs(rows: list[dict[str, Any]]) -> list[Job]:
    jobs: list[Job] = []
    for r in rows:
        source = _SITE_TO_SOURCE.get(str(_clean(r.get("site")) or "").lower())
        url = _clean(r.get("job_url"))
        if source is None or not url:
            continue
        try:
            jobs.append(
                Job(
                    source=source,
                    source_job_id=str(_clean(r.get("id")) or url),
                    company=_clean(r.get("company")) or "Unknown",
                    title=_clean(r.get("title")) or "",
                    location=_clean(r.get("location")),
                    url=url,
                    apply_url=_clean(r.get("job_url_direct")),
                    posted_at=_posted(r.get("date_posted")),
                    description=_clean(r.get("description")),
                )
            )
        except ValueError as exc:
            log.warning(
                "jobspy_row_skipped", extra={"site": r.get("site"), "error": str(exc)[:200]}
            )
    return jobs


Scraper = Callable[..., Any]  # jobspy.scrape_jobs signature; injectable for tests


def _is_rate_limited(err: str) -> bool:
    return "429" in err


def _run_search(
    scraper: Scraper, sites: list[str], term: str, search: JobSpySearch, country: str
) -> tuple[list[Job], dict[str, str]]:
    """One search across `sites`. Returns jobs and per-site errors; never raises."""
    try:
        df = scraper(
            site_name=sites,
            search_term=term,
            location=country,
            country_indeed=country,
            hours_old=search.hours_old,
            results_wanted=search.results_per_search,
            fetch_description=False,
            verbose=0,
        )
    except Exception as exc:  # third-party scraper: any failure means "skip this search"
        return [], {",".join(sites): f"{exc.__class__.__name__}: {exc}"}
    site_errors = {str(k): str(v) for k, v in (df.attrs.get("errors") or {}).items()}
    return rows_to_jobs(df.to_dict(orient="records")), site_errors


def fetch_jobspy(
    search: JobSpySearch,
    *,
    country: str = "India",
    scraper: Scraper | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[Job], list[str]]:
    """Run each search term once per site group. Errors are returned, not raised.

    LinkedIn rate-limits bursts (HTTP 429), so it runs separately with long pauses and is
    dropped for the day after two consecutive 429s — no proxies or evasion (D-003).
    """
    if scraper is None:
        from jobspy import scrape_jobs  # imported lazily: heavy import, optional source

        scraper = scrape_jobs
    other_sites = [s for s in search.sites if s != "linkedin"]
    use_linkedin = "linkedin" in search.sites
    jobs: list[Job] = []
    errors: list[str] = []

    for i, term in enumerate(search.search_terms):
        if other_sites:
            if i:
                sleep(PAUSE_BETWEEN_SEARCHES_S)
            found, errs = _run_search(scraper, other_sites, term, search, country)
            jobs += found
            errors += [f"jobspy '{term}' {site}: {err}" for site, err in errs.items()]

    consecutive_429 = 0
    for i, term in enumerate(search.search_terms):
        if not use_linkedin:
            break
        if i:
            sleep(LINKEDIN_PAUSE_S)
        found, errs = _run_search(scraper, ["linkedin"], term, search, country)
        jobs += found
        errors += [f"jobspy '{term}' {site}: {err}" for site, err in errs.items()]
        consecutive_429 = consecutive_429 + 1 if any(map(_is_rate_limited, errs.values())) else 0
        if consecutive_429 >= 2:
            errors.append("jobspy linkedin: rate-limited twice in a row, skipped for today")
            break
    return jobs, errors
