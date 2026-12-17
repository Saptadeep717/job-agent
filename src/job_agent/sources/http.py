"""Shared HTTP client: timeouts, retries with exponential backoff, an honest User-Agent.

Retries are only for idempotent GETs, and only for failures that are likely temporary:
connection errors and timeouts, HTTP 429 and 5xx. Backoff is exponential with full jitter and a
cap, and a server's `Retry-After` is honoured (also capped) so we never hammer a source.
"""

import logging
import random
import time
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

log = logging.getLogger(__name__)

USER_AGENT = "job-agent/0.1 (personal job search; low volume)"
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


def make_client(timeout_s: float) -> httpx.Client:
    # transport retries= re-tries only failed connection attempts; get_json() adds the rest.
    transport = httpx.HTTPTransport(retries=2)
    return httpx.Client(
        timeout=timeout_s,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        follow_redirects=True,
        transport=transport,
    )


def backoff_delay(
    attempt: int, base_s: float = 1.0, cap_s: float = 8.0, rng: Callable[[], float] = random.random
) -> float:
    """Full-jitter exponential backoff: random in [0, min(cap, base * 2**attempt)]."""
    return rng() * min(cap_s, base_s * (2**attempt))


def retry_after_s(resp: httpx.Response, cap_s: float) -> float | None:
    """Seconds from a Retry-After header (seconds or HTTP date), capped; None if absent/invalid."""
    value = resp.headers.get("Retry-After")
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError):
            return None
    return max(0.0, min(cap_s, seconds))


def get_json(
    client: httpx.Client,
    url: str,
    params: dict[str, Any] | None = None,
    *,
    attempts: int = 3,
    base_s: float = 1.0,
    cap_s: float = 8.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """GET and decode JSON, retrying temporary failures. Raises the last error otherwise."""
    for attempt in range(attempts):
        last = attempt == attempts - 1
        try:
            resp = client.get(url, params=params)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if last:
                raise
            delay = backoff_delay(attempt, base_s, cap_s)
            log.info(
                "http_retry",
                extra={"url": url, "attempt": attempt + 1, "wait_s": round(delay, 2),
                       "reason": exc.__class__.__name__},
            )  # fmt: skip
            sleep(delay)
            continue
        if resp.status_code in RETRY_STATUS and not last:
            server = retry_after_s(resp, cap_s)
            delay = backoff_delay(attempt, base_s, cap_s) if server is None else server
            log.info(
                "http_retry",
                extra={"url": url, "attempt": attempt + 1, "wait_s": round(delay, 2),
                       "reason": f"HTTP {resp.status_code}"},
            )  # fmt: skip
            sleep(delay)
            continue
        resp.raise_for_status()
        return resp.json()
    raise AssertionError("unreachable")  # pragma: no cover
