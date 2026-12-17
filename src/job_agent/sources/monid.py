"""Google Jobs through the Monid tool gateway (D-025): optional, paid, run only on request.

Never part of `fetch` or `/hunt`; only `job-agent fetch-deep` (and the /deep-hunt skill) call it.
Each call costs a few hundredths of a cent; a per-run cost cap stops the run before it is
exceeded, and an empty balance (HTTP 402) stops it cleanly, keeping what was fetched.

API: POST https://api.monid.ai/v1/run {provider, endpoint, input, maxCost} with a Bearer key.
"""

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from job_agent.models import Job, JobSource
from job_agent.pipeline.normalise import normalise_company
from job_agent.sources.http import backoff_delay

log = logging.getLogger(__name__)

BASE_URL = "https://api.monid.ai"
PROVIDER = "litescrape"
ENDPOINT = "/google/jobs"
PER_CALL_CEILING = 0.001  # refuse a single call if Monid's estimate is above this (price drift)

# Google's two-letter `gl` codes for common target countries (unknown -> not sent).
COUNTRY_CODES = {
    "india": "in", "united states": "us", "usa": "us", "united kingdom": "uk", "uk": "uk",
    "canada": "ca", "germany": "de", "netherlands": "nl", "singapore": "sg", "australia": "au",
    "ireland": "ie", "france": "fr", "united arab emirates": "ae", "uae": "ae",
}  # fmt: skip

# Apply-link preference: company ATS form > company careers page > job boards > aggregators.
_ATS = ("greenhouse.io", "lever.co", "ashbyhq.com")
# Company-run job systems: a careers page even when the host doesn't name the company.
_COMPANY_SYSTEMS = (
    "myworkdayjobs.com", "smartrecruiters.com", "icims.com", "successfactors.", "taleo.net",
)  # fmt: skip
_BOARDS = ("naukri.com", "instahyre.com", "wellfound.com", "cutshort.io", "indeed.")
_AGGREGATORS = ("linkedin.com", "shine.com", "bebee.com", "jobrapido", "jobleads", "glassdoor.")


class MonidError(Exception):
    """A Monid call failed in a way that should stop the run."""


class MonidBalanceError(MonidError):
    """The wallet is empty (HTTP 402)."""


@dataclass
class MonidFetch:
    jobs: list[Job] = field(default_factory=list)
    calls: int = 0
    cost_usd: float = 0.0
    errors: list[str] = field(default_factory=list)
    stopped: str | None = None  # why the run ended early (cost cap, balance, ...)


def country_code(country: str) -> str | None:
    return COUNTRY_CODES.get(country.strip().lower())


def _company_token(company: str | None) -> str | None:
    """'Thermo Fisher Scientific' -> 'thermo'; used to recognise the company's own site."""
    words = normalise_company(company or "").split()
    return words[0] if words and len(words[0]) >= 3 else None


def link_rank(url: str, company: str | None = None) -> int:
    """Lower is better: 0 ATS form, 1 company's own careers site, 2 job board, 3 aggregator."""
    host = urlparse(url).netloc.lower()
    if host.endswith(_ATS):
        return 0
    if any(a in host for a in _AGGREGATORS):
        return 3
    if any(b in host for b in _BOARDS):
        return 2
    token = _company_token(company)
    if any(c in host for c in _COMPANY_SYSTEMS) or (token and token in host.replace("-", "")):
        return 1
    return 2  # unknown site: treat as a job board, never as the company's own page


def best_links(
    options: list[dict[str, Any]], fallback: str, company: str | None = None
) -> tuple[str, str | None]:
    """(listing url, apply url): apply url only for an ATS form or the company's own site."""
    links = [
        o["link"]
        for o in options
        if isinstance(o.get("link"), str) and o["link"].startswith("http")
    ]
    if not links:
        return fallback, None
    best = min(links, key=lambda u: link_rank(u, company))  # ties keep Google's order
    return links[0], best if link_rank(best, company) <= 1 else None


_AGO = re.compile(r"(\d+)\s*\+?\s*(minute|hour|day|week|month)s?\s+ago", re.I)


def parse_posted(text: str | None, now: datetime) -> datetime | None:
    """'5 hours ago' / '3 days ago' / '1 month ago' -> an approximate UTC datetime."""
    m = _AGO.search(text or "")
    if not m:
        return None
    n, unit = int(m[1]), m[2].lower()
    days = {"minute": n / 1440, "hour": n / 24, "day": n, "week": 7 * n, "month": 30 * n}[unit]
    return now - timedelta(days=days)


def _salary_label(attributes: object) -> str | None:
    """Google's salary chip, e.g. "₹10L–₹25L a year" (attributes: [{"label": ...}])."""
    if not isinstance(attributes, list):
        return None
    for a in attributes:
        label = a.get("label") if isinstance(a, dict) else None
        if isinstance(label, str) and re.search(r"[₹$€£]|\b(?:lpa|a year|a month)\b", label, re.I):
            return label
    return None


def parse_job(item: dict[str, Any], now: datetime) -> Job | None:
    """One Google Jobs result -> Job, or None if required fields are missing/invalid."""
    job_id, title, company = item.get("job_id"), item.get("title"), item.get("company_name")
    if not (job_id and title and company):
        return None
    options = item.get("apply_options") or []
    description = item.get("description")
    salary = _salary_label(item.get("attributes"))
    if salary and (not description or salary not in description):
        description = f"{description or ''}\n\nSalary: {salary}".strip()
    url, apply_url = best_links(options, item.get("link") or "", str(company))
    try:
        return Job(
            source=JobSource.MONID,
            source_job_id=str(job_id),
            company=str(company).strip(),
            title=str(title).strip(),
            location=item.get("location"),
            url=url,
            apply_url=apply_url,
            posted_at=parse_posted(item.get("posted"), now),
            description=description,
        )
    except ValidationError as exc:
        log.warning(
            "google_job_skipped", extra={"job_id": job_id, "error": str(exc.errors()[:1])[:200]}
        )
        return None


class MonidClient:
    def __init__(self, api_key: str, timeout_s: float = 90.0, base_url: str = BASE_URL) -> None:
        self._http = httpx.Client(
            base_url=base_url,
            timeout=timeout_s,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        )

    def __enter__(self) -> "MonidClient":
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def _json(self, resp: httpx.Response) -> dict[str, Any]:
        if resp.status_code == 401:
            raise MonidError("Monid rejected the API key (401): check MONID_API_KEY")
        if resp.status_code == 402:
            raise MonidBalanceError("Monid balance is empty: top up at https://app.monid.ai")
        try:
            data = resp.json()
        except ValueError as exc:
            raise MonidError(f"Monid returned non-JSON (HTTP {resp.status_code})") from exc
        if not isinstance(data, dict):
            raise MonidError(f"unexpected Monid response (HTTP {resp.status_code})")
        return data

    def balance(self) -> float:
        data = self._json(self._http.get("/v1/wallet/balance"))
        return float(data.get("balance", {}).get("value", 0.0))

    def price_per_call(self) -> float:
        """Free: the endpoint's current listed price."""
        data = self._json(
            self._http.post("/v1/inspect", json={"provider": PROVIDER, "endpoint": ENDPOINT})
        )
        return float(data.get("price", {}).get("amount", {}).get("value", 0.0))

    def run(self, query: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """One paid call. Returns (provider HTTP status, run body)."""
        resp = self._http.post(
            "/v1/run",
            json={
                "provider": PROVIDER,
                "endpoint": ENDPOINT,
                "input": {"queryParams": query},
                "maxCost": PER_CALL_CEILING,
                "tag": "job-agent",
            },
        )
        data = self._json(resp)
        if resp.status_code == 400 and data.get("errorCode") == "MAX_COST_EXCEEDED":
            raise MonidError("Monid price rose above the per-call ceiling; run stopped")
        return resp.status_code, data


def charged(run: dict[str, Any]) -> float:
    """What a run actually cost (billing.reportedCost, micro-dollars), else 0."""
    cost = (run.get("billing") or {}).get("reportedCost") or {}
    value = cost.get("value") or 0
    return float(value) / 1_000_000 if cost.get("unit") == "MICRO_DOLLAR" else float(value)


def build_queries(terms: list[str], cities: list[str], country: str) -> list[dict[str, Any]]:
    gl = country_code(country)
    queries = []
    for city in cities:
        for term in terms:
            q: dict[str, Any] = {"q": f"{term} jobs in {city}", "hl": "en"}
            if gl:
                q["gl"] = gl
            queries.append(q)
    return queries


def fetch_google_jobs(
    client: MonidClient,
    queries: list[dict[str, Any]],
    *,
    pages: int,
    max_cost: float,
    price: float,
    now: datetime | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> MonidFetch:
    """Run each query for up to `pages` pages, never letting the run cost exceed `max_cost`."""
    now = now or datetime.now(UTC)
    out = MonidFetch()
    seen: set[str] = set()
    for base in queries:
        query: dict[str, Any] | None = dict(base)
        for _ in range(pages):
            if query is None:
                break
            if out.cost_usd + price > max_cost + 1e-12:
                out.stopped = f"cost cap ${max_cost:.4f} reached"
                return out
            try:
                status, run = _run_with_retry(client, query, out, sleep)
            except MonidError as exc:
                out.errors.append(str(exc))
                out.stopped = str(exc)
                return out
            if status != 200:
                out.errors.append(f"'{base['q']}': provider HTTP {status} (page skipped)")
                break
            output = run.get("output") or {}
            for item in output.get("jobs_results") or []:
                job = parse_job(item, now)
                if job and job.source_job_id not in seen:
                    seen.add(job.source_job_id)
                    out.jobs.append(job)
            nxt = (output.get("litescrape_pagination") or {}).get("next") or {}
            query = nxt.get("queryParams")
    return out


RETRY_BASE_S = 2.0  # backoff before the single retry (jittered: 0-4 s)


def _run_with_retry(
    client: MonidClient,
    query: dict[str, Any],
    out: MonidFetch,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, dict[str, Any]]:
    """One retry, after a jittered backoff, for provider 5xx/408 and timeouts.

    Failed runs are not billed. A POST to /v1/run is safe to repeat: a failed run created nothing.
    """
    for attempt in (1, 2):
        try:
            status, run = client.run(query)
        except httpx.TimeoutException:
            out.calls += 1
            if attempt == 2:
                return 408, {}
            sleep(backoff_delay(1, RETRY_BASE_S))
            continue
        except httpx.HTTPError as exc:
            raise MonidError(f"network error talking to Monid: {exc}") from exc
        out.calls += 1
        out.cost_usd += charged(run)
        provider_status = (run.get("providerResponse") or {}).get("httpStatus", status)
        if provider_status in (408, 500, 502, 503, 504) and attempt == 1:
            sleep(backoff_delay(1, RETRY_BASE_S))
            continue
        return int(provider_status), run
    return 503, {}  # pragma: no cover - loop always returns
