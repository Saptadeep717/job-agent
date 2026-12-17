"""Discovery run (D-019): fetch → raw snapshot → rule filters → rejected.csv → upsert passed jobs.

`refilter` re-applies the current rules to saved raw snapshots without fetching again.
"""

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from job_agent import models
from job_agent.config import Settings
from job_agent.db import make_engine, session_scope
from job_agent.pipeline.filters import evaluate
from job_agent.pipeline.prescore import prescore
from job_agent.pipeline.rawstore import prune, read_raw, write_raw, write_rejected
from job_agent.profile import Profile
from job_agent.sources.ats import CompanyBoard, SourceError, fetch_board
from job_agent.sources.http import make_client
from job_agent.sources.jobspy_source import fetch_jobspy
from job_agent.sources.monid import MonidClient, MonidError, build_queries, fetch_google_jobs
from job_agent.tracker.models import Run
from job_agent.tracker.queries import last_successful_fetch
from job_agent.tracker.repository import Candidate, JobRepository, UpsertStats

log = logging.getLogger(__name__)
MAX_LOOKBACK_HOURS = 168  # JobSpy search window cap: 7 days


@dataclass
class DiscoveryResult:
    fetched: int = 0
    passed: int = 0
    rejected: int = 0
    boards_ok: int = 0
    boards_failed: int = 0
    # Boards that answered with at least one job: their listing is complete, so a stored job
    # from one of them that is no longer listed has closed (D-033).
    complete_boards: set[str] = field(default_factory=set)
    closed: int = 0
    errors: list[str] = field(default_factory=list)
    reject_reasons: dict[str, int] = field(default_factory=dict)
    deactivated: int = 0
    skipped_fresh: datetime | None = None  # set when --if-stale found a recent fetch
    jobspy_hours_old: int | None = None
    raw_path: Path | None = None
    rejected_path: Path | None = None
    upsert: UpsertStats | None = None
    # fetch-deep only
    monid_calls: int = 0
    monid_cost_usd: float = 0.0
    monid_estimate_usd: float = 0.0
    monid_balance_usd: float | None = None
    monid_stopped: str | None = None
    new_job_ids: list[int] = field(default_factory=list)


def _fetch_ats(
    boards: list[CompanyBoard], settings: Settings, result: DiscoveryResult
) -> list[models.Job]:
    """All boards, `http_concurrency` at a time (I/O-bound; results kept in board order)."""
    jobs: list[models.Job] = []
    with (
        make_client(settings.http_timeout_s) as client,
        ThreadPoolExecutor(max_workers=settings.http_concurrency) as pool,
    ):
        futures = [pool.submit(fetch_board, client, board) for board in boards]
        for future in futures:
            try:
                found = future.result()
            except SourceError as exc:
                result.boards_failed += 1
                result.errors.append(str(exc))
                log.warning("board_failed", extra={"error": str(exc)})
                continue
            result.boards_ok += 1
            if found:  # an empty answer may be an outage or API change: never close on it
                result.complete_boards.add(found[0].company)
            jobs.extend(found)
    return jobs


def _classify(
    jobs: list[models.Job], profile: Profile, result: DiscoveryResult
) -> tuple[list[Candidate], list[tuple[models.Job, list[str]]]]:
    candidates: list[Candidate] = []
    rejected: list[tuple[models.Job, list[str]]] = []
    for job in jobs:
        outcome = evaluate(job, profile)
        if outcome.passed:
            candidates.append(Candidate(job, outcome, prescore(job, outcome, profile)))
            continue
        rejected.append((job, outcome.reasons))
        for reason in outcome.reasons:
            key = reason.split(":")[0]  # group "location not targeted: X" by kind
            result.reject_reasons[key] = result.reject_reasons.get(key, 0) + 1
    result.passed, result.rejected = len(candidates), len(rejected)
    return candidates, rejected


_LOGGED_STATS = (
    "mode", "fetched", "passed", "rejected", "new_jobs", "new_sightings", "boards_failed",
    "deactivated", "closed", "monid_calls", "monid_cost_usd",
)  # fmt: skip


def _log_run(run_id: int, stats: dict[str, object] | None) -> None:
    """One structured summary line per run (counts only, no job content)."""
    fields = {k: (stats or {}).get(k) for k in _LOGGED_STATS}
    log.info("run_finished", extra={"run_id": run_id, **{k: v for k, v in fields.items() if v}})


def _run_stats(result: DiscoveryResult, mode: str) -> dict[str, object]:
    u = result.upsert or UpsertStats()
    return {
        "mode": mode,
        "fetched": result.fetched,
        "passed": result.passed,
        "rejected": result.rejected,
        "reject_reasons": result.reject_reasons,
        "boards_ok": result.boards_ok,
        "boards_failed": result.boards_failed,
        "jobspy_hours_old": result.jobspy_hours_old,
        "deactivated": result.deactivated,
        "closed": result.closed,
        "new_jobs": u.new_jobs,
        "new_sightings": u.new_sightings,
        "seen_again": u.seen_again,
        "by_source": u.by_source,
        "monid_calls": result.monid_calls,
        "monid_cost_usd": round(result.monid_cost_usd, 6),
        "raw_path": str(result.raw_path) if result.raw_path else None,
        "rejected_path": str(result.rejected_path) if result.rejected_path else None,
    }


def run_discovery(
    settings: Settings,
    profile: Profile,
    boards: list[CompanyBoard],
    *,
    use_ats: bool,
    use_jobspy: bool,
    dry_run: bool,
    if_stale_hours: float | None = None,
) -> DiscoveryResult:
    """Fetch, snapshot, filter and save. With `if_stale_hours`, skip if a recent fetch exists.

    JobSpy searches back to the last successful fetch (min 24 h, max 7 days) so days you
    don't run it are not lost; company boards always list every open job anyway.
    """
    result = DiscoveryResult()
    engine = make_engine(settings.database_url)
    now = datetime.now(UTC)
    with session_scope(engine) as session:
        last = last_successful_fetch(session)
    if if_stale_hours is not None and last and now - last < timedelta(hours=if_stale_hours):
        result.skipped_fresh = last
        return result
    since_last_h = math.ceil((now - last).total_seconds() / 3600) if last else 24
    result.jobspy_hours_old = max(24, min(MAX_LOOKBACK_HOURS, since_last_h))

    fetched: list[models.Job] = []
    if use_ats:
        fetched += _fetch_ats(boards, settings, result)
    if use_jobspy:
        search = profile.jobspy.model_copy(update={"hours_old": result.jobspy_hours_old})
        js_jobs, js_errors = fetch_jobspy(search, country=profile.targets.country)
        fetched += js_jobs
        result.errors += js_errors
    result.fetched = len(fetched)
    candidates, rejected = _classify(fetched, profile, result)
    if dry_run:
        return result

    today = datetime.now(ZoneInfo(settings.timezone)).date()  # snapshot folders use local date
    with session_scope(engine) as session:
        run = Run(kind="discovery")
        session.add(run)
        session.flush()
        result.raw_path = write_raw(settings.raw_dir, today, run.id, fetched)
        result.rejected_path = write_rejected(settings.raw_dir, today, run.id, rejected)
        repo = JobRepository(session, list(profile.targets.locations))
        result.upsert = repo.upsert(candidates)
        result.closed = repo.close_missing(
            result.complete_boards, {(j.source, j.source_job_id) for j in fetched}
        )
        run.finished_at = datetime.now(UTC)
        nothing_worked = result.fetched == 0 and (result.boards_failed > 0 or result.errors)
        run.status = "failed" if nothing_worked else "succeeded"
        run.stats = _run_stats(result, "fetch")
        _log_run(run.id, run.stats)
        run.errors = [{"message": e} for e in result.errors]
    prune(settings.raw_dir, today, settings.raw_retention_days)
    return result


@dataclass(frozen=True)
class MonidPlan:
    pages: int = 3
    max_cost_usd: float = 0.02
    all_cities: bool = False


def run_monid(
    settings: Settings,
    profile: Profile,
    plan: MonidPlan,
    *,
    dry_run: bool,
    if_stale_hours: float | None = None,
) -> DiscoveryResult:
    """Paid, explicit discovery through Monid (D-025). Never called by `fetch` or /hunt.

    Same path as `fetch` after fetching: raw snapshot -> rule filters -> dedupe upsert.
    `dry_run` makes only free calls (price + balance) and reports the worst-case cost.
    """
    result = DiscoveryResult()
    if settings.monid_api_key is None:
        raise MonidError("MONID_API_KEY is not set in .env (Monid is optional; see README)")
    engine = make_engine(settings.database_url)
    now = datetime.now(UTC)
    if if_stale_hours is not None:
        with session_scope(engine) as session:
            last = last_successful_fetch(session, mode="monid")
        if last and now - last < timedelta(hours=if_stale_hours):
            result.skipped_fresh = last
            return result

    cities = [loc.name for loc in profile.targets.locations]
    cities = cities if plan.all_cities else cities[:1]
    queries = build_queries(list(profile.jobspy.search_terms), cities, profile.targets.country)
    with MonidClient(settings.monid_api_key.get_secret_value()) as client:
        price = client.price_per_call()
        result.monid_estimate_usd = min(price * len(queries) * plan.pages, plan.max_cost_usd)
        if dry_run:
            result.monid_balance_usd = client.balance()
            return result
        fetched = fetch_google_jobs(
            client, queries, pages=plan.pages, max_cost=plan.max_cost_usd, price=price, now=now
        )
        try:
            result.monid_balance_usd = client.balance()
        except MonidError:
            result.monid_balance_usd = None
    result.monid_calls, result.monid_cost_usd = fetched.calls, fetched.cost_usd
    result.monid_stopped, result.errors = fetched.stopped, list(fetched.errors)
    result.fetched = len(fetched.jobs)
    candidates, rejected = _classify(fetched.jobs, profile, result)

    today = datetime.now(ZoneInfo(settings.timezone)).date()
    with session_scope(engine) as session:
        run = Run(kind="discovery")
        session.add(run)
        session.flush()
        result.raw_path = write_raw(settings.raw_dir, today, run.id, fetched.jobs)
        result.rejected_path = write_rejected(settings.raw_dir, today, run.id, rejected)
        repo = JobRepository(session, list(profile.targets.locations))
        result.upsert = repo.upsert(candidates)
        result.new_job_ids = list(result.upsert.new_job_ids)
        run.finished_at = datetime.now(UTC)
        run.status = "failed" if result.fetched == 0 and result.errors else "succeeded"
        run.stats = _run_stats(result, "monid")
        _log_run(run.id, run.stats)
        run.errors = [{"message": e} for e in result.errors]
    return result


def run_refilter(settings: Settings, profile: Profile, *, days: int) -> DiscoveryResult:
    """Re-apply current rules to raw snapshots from the last `days` days (no fetching)."""
    result = DiscoveryResult()
    since: date = datetime.now(ZoneInfo(settings.timezone)).date() - timedelta(days=days)
    jobs = list(read_raw(settings.raw_dir, since))
    result.fetched = len(jobs)
    candidates, rejected = _classify(jobs, profile, result)
    engine = make_engine(settings.database_url)
    with session_scope(engine) as session:
        run = Run(kind="discovery", status="succeeded", finished_at=datetime.now(UTC))
        session.add(run)
        session.flush()
        repo = JobRepository(session, list(profile.targets.locations))
        result.upsert = repo.upsert(candidates)
        # Stricter rules: stored jobs whose postings now fail are hidden, never deleted.
        result.deactivated = repo.deactivate_rejected(
            rejected={(j.source, j.source_job_id) for j, _ in rejected},
            passed={(c.job.source, c.job.source_job_id) for c in candidates},
        )
        run.stats = _run_stats(result, f"refilter:{days}d")
        _log_run(run.id, run.stats)
    return result


def run_import(
    settings: Settings,
    profile: Profile,
    jobs: list[models.Job],
    *,
    mode: str,
    force: bool,
    errors: list[str],
) -> DiscoveryResult:
    """Save imported jobs (alert emails / pasted links) through the same filters and snapshot.

    `force` keeps jobs that fail the filters (for links the user chose deliberately).
    """
    result = DiscoveryResult(fetched=len(jobs), errors=list(errors))
    candidates, rejected = _classify(jobs, profile, result)
    if force and rejected:
        for job, _ in rejected:
            outcome = evaluate(job, profile)
            candidates.append(Candidate(job, outcome, prescore(job, outcome, profile)))
        result.passed, result.rejected, rejected = len(candidates), 0, []
    today = datetime.now(ZoneInfo(settings.timezone)).date()
    engine = make_engine(settings.database_url)
    with session_scope(engine) as session:
        run = Run(kind="discovery", status="succeeded", finished_at=datetime.now(UTC))
        session.add(run)
        session.flush()
        result.raw_path = write_raw(settings.raw_dir, today, run.id, jobs)
        result.rejected_path = write_rejected(settings.raw_dir, today, run.id, rejected)
        result.upsert = JobRepository(session, list(profile.targets.locations)).upsert(candidates)
        run.stats = _run_stats(result, mode)
        _log_run(run.id, run.stats)
        run.errors = [{"message": e} for e in result.errors]
    return result
