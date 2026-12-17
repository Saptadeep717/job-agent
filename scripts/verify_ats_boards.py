"""Find which public ATS job board (Greenhouse, Lever, Ashby) each candidate company uses.

Usage:
    uv run python scripts/verify_ats_boards.py CANDIDATES.txt OUT.yaml \
        [--profile private/profile.yaml]

For every company it tries the hinted slugs (or a slug derived from the name) against the
three public job-board APIs, and records the first board that answers, with total jobs and
jobs in your region (your profile's cities, their aliases and country). Nothing is guessed:
companies with no verified board are listed as `unverified` so they can be fixed by hand.
Requests are few, concurrency-limited and time-limited, and use only public endpoints.
"""

import asyncio
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from job_agent.sources.http import RETRY_STATUS, backoff_delay, retry_after_s

ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
}
DEFAULT_REGION_WORDS = ("india",)  # used only when no profile is available
CONCURRENCY = 8
TIMEOUT_S = 15.0


def parse_candidates(path: Path) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, _, hints = line.partition("|")
        slugs = [s.strip().lower() for s in hints.split(",") if s.strip()]
        if not slugs:
            slugs = [re.sub(r"[^a-z0-9]", "", name.lower())]
        out.append((name.strip(), slugs))
    return out


def _locations(ats: str, job: dict[str, Any]) -> list[str]:
    if ats == "greenhouse":
        return [str((job.get("location") or {}).get("name", ""))]
    if ats == "lever":
        cats = job.get("categories") or {}
        return [str(cats.get("location", "")), *map(str, cats.get("allLocations") or [])]
    # ashby
    locs = [str(job.get("location", ""))]
    locs += [str(s.get("location", "")) for s in job.get("secondaryLocations") or []]
    return locs


def _jobs(ats: str, payload: Any) -> list[dict[str, Any]]:
    if ats == "lever":
        return payload if isinstance(payload, list) else []
    return list((payload or {}).get("jobs") or [])


def region_words(profile_path: Path | None) -> tuple[str, ...]:
    if profile_path is None or not profile_path.is_file():
        return DEFAULT_REGION_WORDS
    from job_agent.profile import load_profile

    profile = load_profile(profile_path)
    words = {profile.targets.country.lower()}
    for loc in profile.targets.locations:
        words.update(loc.all_names())
    return tuple(sorted(words))


REGION_WORDS: tuple[str, ...] = DEFAULT_REGION_WORDS


def _in_region(ats: str, job: dict[str, Any]) -> bool:
    return any(w in loc.lower() for loc in _locations(ats, job) for w in REGION_WORDS)


class TemporaryFailure(Exception):
    """A board could not be checked (timeouts, 429, 5xx after retries): not proof it is absent."""


ATTEMPTS = 3


async def _get(client: httpx.AsyncClient, url: str) -> httpx.Response:
    """GET with retries + jittered exponential backoff for temporary failures (as in the app)."""
    for attempt in range(ATTEMPTS):
        last = attempt == ATTEMPTS - 1
        try:
            resp = await client.get(url)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if last:
                raise TemporaryFailure(f"{exc.__class__.__name__}") from exc
            await asyncio.sleep(backoff_delay(attempt))
            continue
        if resp.status_code in RETRY_STATUS:
            if last:
                raise TemporaryFailure(f"HTTP {resp.status_code}")
            server = retry_after_s(resp, cap_s=8.0)
            await asyncio.sleep(backoff_delay(attempt) if server is None else server)
            continue
        return resp
    raise AssertionError("unreachable")  # pragma: no cover


async def probe(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, ats: str, slug: str
) -> list[dict[str, Any]] | None:
    """The board's jobs, or None if this ATS has no such board. Raises TemporaryFailure."""
    async with sem:
        resp = await _get(client, ENDPOINTS[ats].format(slug=slug))
    if resp.status_code != 200:
        return None
    try:
        jobs = _jobs(ats, resp.json())
    except ValueError:
        return None
    # Lever answers 200 with [] for unknown slugs; an empty board is not proof of existence.
    if ats == "lever" and not jobs:
        return None
    return jobs


async def verify(
    client: httpx.AsyncClient, sem: asyncio.Semaphore, name: str, slugs: list[str]
) -> dict[str, Any]:
    problems: list[str] = []
    for slug in slugs:
        for ats in ENDPOINTS:
            try:
                jobs = await probe(client, sem, ats, slug)
            except TemporaryFailure as exc:
                problems.append(f"{ats}:{slug} {exc}")
                continue
            if jobs is None:
                continue
            in_region = sum(1 for j in jobs if _in_region(ats, j))
            return {
                "name": name,
                "ats": ats,
                "token": slug,
                "total_jobs": len(jobs),
                "region_jobs": in_region,
            }
    if problems:  # couldn't rule the company out: say so instead of "unverified"
        return {"name": name, "ats": None, "token": None, "tried": slugs, "errors": problems}
    return {"name": name, "ats": None, "token": None, "tried": slugs}


async def verify_all(candidates: list[tuple[str, list[str]]]) -> list[dict[str, Any]]:
    sem = asyncio.Semaphore(CONCURRENCY)
    headers = {"User-Agent": "job-agent/0.1 (personal job search; low volume)"}
    client = httpx.AsyncClient(timeout=TIMEOUT_S, headers=headers, follow_redirects=True)
    async with client:
        return list(await asyncio.gather(*(verify(client, sem, n, s) for n, s in candidates)))


def main(src: Path, dst: Path) -> int:
    candidates = parse_candidates(src)
    results = asyncio.run(verify_all(candidates))

    verified = sorted((r for r in results if r["ats"]), key=lambda r: -r["region_jobs"])
    unverified = [r for r in results if not r["ats"] and not r.get("errors")]
    failed = [r for r in results if not r["ats"] and r.get("errors")]
    doc = {
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "companies": verified,
        "unverified": [{"name": r["name"], "tried": r["tried"]} for r in unverified],
        "could_not_check": [{"name": r["name"], "errors": r["errors"]} for r in failed],
    }
    dst.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")

    with_region = [r for r in verified if r["region_jobs"] > 0]
    print(
        f"candidates: {len(candidates)} | verified boards: {len(verified)} "
        f"(in your region now: {len(with_region)}) | unverified: {len(unverified)}"
        f" | could not check (retry later): {len(failed)}"
    )
    for ats in ENDPOINTS:
        print(f"  {ats:<10} {sum(1 for r in verified if r['ats'] == ats)}")
    print(f"written: {dst}")
    return 0


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("candidates", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", type=Path, default=Path("private/profile.yaml"))
    args = parser.parse_args()
    REGION_WORDS = region_words(args.profile)
    print(f"region words: {', '.join(REGION_WORDS)}")
    sys.exit(main(args.candidates, args.output))
