"""Command-line entry point (`uv run job-agent ...`)."""

import contextlib
import json
import subprocess
import sys
import time
import webbrowser
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
import typer
import yaml
from rich.table import Table
from rich.text import Text
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from job_agent import __version__, schedule, ui
from job_agent.apply.answers import (
    answers_path,
    cover_letter_path,
    load_answers,
    questions_path,
    save_questions,
)
from job_agent.apply.channel import application_channel, how_to_apply
from job_agent.apply.form import fill_form
from job_agent.apply.prep import prepare_application
from job_agent.apply.voluntary import load_voluntary
from job_agent.config import get_settings
from job_agent.db import make_engine, session_scope
from job_agent.facts import load_facts
from job_agent.logging_setup import configure_logging
from job_agent.models import JobSource
from job_agent.pipeline.discover import (
    DiscoveryResult,
    MonidPlan,
    run_discovery,
    run_import,
    run_monid,
    run_refilter,
)
from job_agent.pipeline.pay import Pay, PayView, describe
from job_agent.pipeline.prescore import pay_below_minimum
from job_agent.profile import load_profile
from job_agent.resume.render import ResumeCheckError
from job_agent.sources import gmail_alerts
from job_agent.sources.ats import load_boards
from job_agent.sources.http import make_client
from job_agent.sources.importer import ImportLine, build_jobs, parse_lines
from job_agent.sources.monid import MonidError
from job_agent.tracker.excel import export_xlsx
from job_agent.tracker.models import Application
from job_agent.tracker.models import Job as JobRow
from job_agent.tracker.queries import (
    gap_report,
    job_detail,
    job_to_dict,
    last_successful_fetch,
    list_applications,
    mark_applied,
    mark_outcome,
    open_jobs,
    pending_count,
    pending_jobs,
    save_evaluation,
    skip_job,
)
from job_agent.tracker.report import (
    build_report,
    export_csv,
    export_rows,
    render_markdown,
)
from job_agent.tracker.repository import JobRepository
from job_agent.triage.score import ScoreIn, resolve_level

DEFAULT_PROFILE = Path("private/profile.yaml")
DEFAULT_COMPANIES = Path("private/companies.yaml")
DEFAULT_FACTS = Path("private/facts.yaml")
DEFAULT_VOLUNTARY = Path("private/voluntary.yaml")  # opt-in self-identification answers
EXIT_NOT_FILLABLE = 3  # `fill`: the link is not an ATS form; scripts fall back to `apply`

# Commands that change the tracker; after any of them succeeds the workbook is refreshed.
WRITE_COMMANDS = {
    "fetch", "fetch-deep", "fetch-monid", "import", "refilter", "rekey", "save-score",
    "apply", "fill", "done", "skip", "mark", "fetch-alerts", "daily",
}  # fmt: skip


_invoked: dict[str, str | None] = {"command": None}  # set by the main callback


def _refresh_workbook(*_: object, **__: object) -> None:
    """Keep private/output/job-tracker.xlsx current (never fails the command that just ran)."""
    if _invoked["command"] not in WRITE_COMMANDS:
        return
    settings = get_settings()
    if not settings.auto_export:
        return
    try:
        _write_workbook(settings.tracker_file)
    except Exception as exc:  # a report refresh must never break the action that just succeeded
        typer.echo(f"note: could not refresh {settings.tracker_file}: {exc}", err=True)
        return
    typer.echo(f"tracker updated: {settings.tracker_file}")


def _pay_view(profile_path: Path = DEFAULT_PROFILE) -> PayView:
    """Your currency and rates for showing pay; plain labels if the profile can't be read."""
    try:
        return load_profile(profile_path).targets.pay_view()
    except (FileNotFoundError, ValueError):
        return PayView()


def _write_workbook(path: Path, open_on: str | None = None) -> dict[str, int]:
    settings = get_settings()
    now = datetime.now(ZoneInfo(settings.timezone))
    with session_scope(make_engine()) as session:
        tz = now.tzinfo or UTC
        rows = export_rows(session, tz, _pay_view())
        return export_xlsx(rows, path, now.date(), now, open_on=open_on)


app = typer.Typer(
    no_args_is_help=True,
    help="Daily job discovery and application prep agent.",
    result_callback=_refresh_workbook,
)


@app.callback()
def _main(ctx: typer.Context) -> None:
    _invoked["command"] = ctx.invoked_subcommand
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


def _check_personal_files(profile_path: Path, facts_path: Path, companies_path: Path) -> bool:
    """Report on private/ files. Returns False if something required is missing or invalid."""
    ok = True
    try:
        profile = load_profile(profile_path)
    except (FileNotFoundError, ValueError) as exc:
        typer.echo(f"failed   profile: {exc}")
        return False
    t = profile.targets
    typer.echo(
        f"ok       profile {profile_path} ({len(t.title_keywords)} title keywords, "
        f"{len(t.locations)} cities, country {t.country})"
    )
    minimum = t.minimum_pay()
    if minimum is not None:
        typer.echo(
            f"ok       minimum pay {minimum.label()} ({minimum.currency}); exchange rates for "
            f"{', '.join(sorted(t.pay_rates)) or 'no other currency'} (others are not compared)"
        )
    for v in profile.resumes.versions:
        exists = v.path.is_file()
        ok = ok and exists
        typer.echo(f"{'ok     ' if exists else 'missing'}  resume '{v.name}' -> {v.path}")
    facts = load_facts(facts_path)
    if not facts_path.is_file():
        typer.echo(f"missing  facts {facts_path} (form answers will all be ASK)")
    else:
        todo = facts.missing()
        typer.echo(
            f"ok       facts ({len(todo)} still ASK{': ' + ', '.join(todo) if todo else ''})"
        )
    if companies_path.is_file():
        typer.echo(f"ok       companies ({len(load_boards(companies_path))} verified boards)")
    else:
        typer.echo(f"missing  companies {companies_path} (run scripts/verify_ats_boards.py)")
    return ok


@app.command("check-config")
def check_config(
    db: bool = typer.Option(False, "--db", help="Also test the database connection."),
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
    facts_path: Annotated[Path, typer.Option("--facts")] = DEFAULT_FACTS,
    companies_path: Annotated[Path, typer.Option("--companies")] = DEFAULT_COMPANIES,
) -> None:
    """Check personal files, optional integrations and the database (never prints secrets)."""
    settings = get_settings()
    files_ok = _check_personal_files(profile_path, facts_path, companies_path)
    for key, present in settings.presence_report().items():
        if key in ("private/ directory", "GOOGLE_CREDENTIALS_FILE"):
            continue
        typer.echo(f"{'ok' if present else 'optional':<8} {key}")
    accounts = gmail_alerts.list_accounts(settings.gmail_token_dir)
    if accounts:
        typer.echo(f"ok       Gmail alerts: {', '.join(accounts)}")
    elif _oauth_client_file().is_file():
        typer.echo("optional Gmail alerts: OAuth client found; run `job-agent gmail-login`")
    else:
        typer.echo("optional Gmail alerts (README: 'Gmail job alerts')")
    if db:
        try:
            with make_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            typer.echo("ok       database connection")
        except OperationalError as exc:
            typer.echo(f"failed   database connection ({exc.orig.__class__.__name__})")
            raise typer.Exit(code=1) from exc
    if not files_ok:
        raise typer.Exit(code=1)


@app.command()
def fetch(
    sources: str = typer.Option("ats,jobspy", help="Comma-separated: ats, jobspy."),
    company: str | None = typer.Option(None, help="Only this company's ATS board (for testing)."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Fetch and count, don't save."),
    if_stale: float | None = typer.Option(
        None, "--if-stale", help="Only fetch if the last successful fetch is older than N hours."
    ),
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
    companies_path: Annotated[Path, typer.Option("--companies")] = DEFAULT_COMPANIES,
) -> None:
    """Fetch all sources, snapshot raw data, filter, and save only passing jobs (deduplicated)."""
    chosen = {s.strip() for s in sources.split(",") if s.strip()}
    unknown = chosen - {"ats", "jobspy"}
    if unknown:
        raise typer.BadParameter(f"unknown sources: {', '.join(sorted(unknown))}")
    profile = load_profile(profile_path)
    boards = load_boards(companies_path) if "ats" in chosen else []
    if company:
        boards = [b for b in boards if b.name.lower() == company.lower()]
        if not boards:
            raise typer.BadParameter(f"no verified board named {company!r} in {companies_path}")

    result = run_discovery(
        get_settings(),
        profile,
        boards,
        use_ats="ats" in chosen,
        use_jobspy="jobspy" in chosen,
        dry_run=dry_run,
        if_stale_hours=if_stale,
    )
    _print_result(result)


def _print_result(result: DiscoveryResult) -> None:
    if result.skipped_fresh:
        typer.echo(
            f"skipped fetch: last successful fetch was at {result.skipped_fresh:%Y-%m-%d %H:%M} UTC"
        )
        return
    if result.jobspy_hours_old:
        typer.echo(f"jobspy lookback: {result.jobspy_hours_old} h")
    typer.echo(
        f"fetched {result.fetched} | passed filters {result.passed} | rejected {result.rejected}"
        f" | boards ok {result.boards_ok}, failed {result.boards_failed}"
    )
    if result.reject_reasons:
        top = sorted(result.reject_reasons.items(), key=lambda kv: -kv[1])
        typer.echo("rejected because: " + ", ".join(f"{k} ({v})" for k, v in top))
    if result.upsert:
        u = result.upsert
        typer.echo(
            f"saved: {u.new_jobs} new jobs, {u.new_sightings} new sightings of known jobs, "
            f"{u.seen_again} seen again | by source: {u.by_source}"
        )
    if result.closed:
        typer.echo(f"closed {result.closed} jobs no longer listed on their company boards")
    if result.deactivated:
        typer.echo(f"deactivated {result.deactivated} stored jobs that now fail the rules")
    if result.raw_path:
        typer.echo(f"raw snapshot: {result.raw_path}")
    if result.rejected_path:
        typer.echo(f"rejected list: {result.rejected_path}")
    for err in result.errors[:10]:
        typer.echo(f"  error: {err}")
    if len(result.errors) > 10:
        typer.echo(f"  … and {len(result.errors) - 10} more errors (stored on the run)")


@app.command("fetch-deep")
def fetch_deep(
    pages: int = typer.Option(3, min=1, max=5, help="Google Jobs pages per search (10 jobs each)."),
    max_cost: float = typer.Option(
        0.02, "--max-cost", min=0.0, max=1.0, help="Stop before this run costs more (USD)."
    ),
    all_cities: bool = typer.Option(
        False, "--all-cities", help="Search every target city, not only the first one."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Free: show searches, price and balance; no paid calls."
    ),
    if_stale: float = typer.Option(
        12.0, "--if-stale", min=0.0, help="Skip (no charge) if Monid already ran within N hours."
    ),
    force: bool = typer.Option(
        False, "--force", help="Fetch again even if Monid ran recently (charged again)."
    ),
    show: int = typer.Option(15, min=0, max=100, help="How many new jobs to list afterwards."),
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
) -> None:
    """PAID, optional: Google Jobs via Monid (D-025). Never run by `fetch` or /hunt."""
    profile = load_profile(profile_path)
    plan = MonidPlan(pages=pages, max_cost_usd=max_cost, all_cities=all_cities)
    try:
        result = run_monid(
            get_settings(),
            profile,
            plan,
            dry_run=dry_run,
            if_stale_hours=None if force else if_stale,
        )
    except MonidError as exc:
        typer.echo(f"monid: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if result.skipped_fresh:
        typer.echo(
            f"skipped Monid: it already ran at {result.skipped_fresh:%Y-%m-%d %H:%M} UTC "
            "(no charge); score with /deep-hunt or `pending --source monid`; --force fetches again"
        )
        return
    cities = [loc.name for loc in profile.targets.locations]
    cities = cities if all_cities else cities[:1]
    searches = len(profile.jobspy.search_terms) * len(cities)
    balance = f"${result.monid_balance_usd:.4f}" if result.monid_balance_usd is not None else "?"
    if dry_run:
        typer.echo(
            f"dry run: {searches} searches ({', '.join(cities)}) x up to {pages} pages; "
            f"worst case ${result.monid_estimate_usd:.4f} (cap ${max_cost:.4f}); "
            f"balance {balance}. Nothing was charged."
        )
        return
    typer.echo(
        f"monid: {result.monid_calls} calls, ${result.monid_cost_usd:.5f} spent, balance {balance}"
    )
    if result.monid_stopped:
        typer.echo(f"monid stopped early: {result.monid_stopped}")
    _print_result(result)
    if not result.new_job_ids or not show:
        return
    with session_scope(make_engine()) as session:
        rows = sorted(
            (session.get(JobRow, i) for i in result.new_job_ids),
            key=lambda j: -(j.prescore or 0) if j else 0,
        )
        table = ui.jobs_table(
            f"New jobs from Monid ({len(rows)})",
            caption=f"showing {min(show, len(rows))} · best pre-score first · "
            "'apply' = company form or careers page",
        )
        _job_columns(table)
        for j in rows[:show]:
            if j is not None:
                _job_row(table, j)
        ui.print_table(table)
    typer.echo("next: /deep-hunt in Claude Code scores them (or /hunt later)")


# --- Gmail job alerts (D-031): read-only Google API, alert senders only -----------------------


def _oauth_client_file() -> Path:
    settings = get_settings()
    return settings.google_credentials_file or settings.gmail_token_dir / "credentials.json"


@app.command("gmail-login")
def gmail_login() -> None:
    """Sign in to a Google account (read-only Gmail) in your browser; repeat to add more."""
    settings = get_settings()
    try:
        email = gmail_alerts.login(
            _oauth_client_file(), settings.gmail_token_dir, settings.http_timeout_s
        )
    except gmail_alerts.GmailError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"signed in: {email} (read-only). Next: job-agent fetch-alerts")


@app.command("gmail-accounts")
def gmail_accounts() -> None:
    """Google accounts signed in for job alerts on this machine."""
    accounts = gmail_alerts.list_accounts(get_settings().gmail_token_dir)
    if not accounts:
        typer.echo("no Gmail account signed in: job-agent gmail-login")
        return
    for a in accounts:
        typer.echo(f"  {a}")


@app.command("gmail-logout")
def gmail_logout(email: Annotated[str, typer.Argument(help="Account to sign out.")]) -> None:
    """Remove this machine's saved sign-in for an account (also revoke it in your Google
    account settings under Security → Third-party access if you want)."""
    removed = gmail_alerts.logout(get_settings().gmail_token_dir, email)
    typer.echo(f"signed out: {email}" if removed else f"not signed in: {email}")


@app.command("fetch-alerts")
def fetch_alerts_cmd(
    account: Annotated[
        str | None, typer.Option(help="Only this signed-in account (default: all).")
    ] = None,
    days: Annotated[
        int | None,
        typer.Option(min=1, max=30, help="Look back N days (default: since the last run)."),
    ] = None,
    no_fetch: Annotated[
        bool, typer.Option("--no-fetch", help="Don't open LinkedIn job pages for details.")
    ] = False,
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
) -> None:
    """Import jobs from LinkedIn/Naukri alert emails in Gmail (read-only; alert senders only)."""
    settings = get_settings()
    profile = load_profile(profile_path)
    accounts = [account] if account else gmail_alerts.list_accounts(settings.gmail_token_dir)
    if not accounts:
        typer.echo("no Gmail account signed in: run `job-agent gmail-login` first", err=True)
        raise typer.Exit(code=1)
    if days is None:
        with session_scope(make_engine()) as session:
            last = last_successful_fetch(session, mode="alerts")
        since = (datetime.now(UTC) - last).days + 1 if last else 7
        days = max(1, min(14, since))
    queries = gmail_alerts.alert_queries(list(profile.jobspy.sites))
    lines: list[ImportLine] = []
    errors: list[str] = []
    for email in accounts:
        try:
            got = gmail_alerts.fetch_alerts(
                settings.gmail_token_dir, email, queries, days, settings.http_timeout_s
            )
        except gmail_alerts.GmailError as exc:
            errors.append(str(exc))
            typer.echo(f"{email}: {exc}", err=True)
            continue
        except httpx.HTTPStatusError as exc:
            errors.append(gmail_alerts.gmail_error_message(exc))
            typer.echo(f"{email}: {gmail_alerts.gmail_error_message(exc)}", err=True)
            continue
        typer.echo(
            f"{email}: {got.emails} alert emails, {len(got.lines)} job links (last {days} d)"
        )
        known = {line.url for line in lines}
        lines += [line for line in got.lines if line.url not in known]
    if not lines:
        typer.echo("no job links found in alert emails")
        if errors and len(errors) == len(accounts):
            raise typer.Exit(code=1)
        return
    if no_fetch:
        built = build_jobs(lines, JobSource.GMAIL_ALERT, None)
    else:
        with make_client(settings.http_timeout_s) as client:
            built = build_jobs(lines, JobSource.GMAIL_ALERT, client)
    result = run_import(
        settings, profile, built.jobs, mode="alerts", force=False, errors=errors + built.errors
    )
    _print_result(result)


# --- daily run + optional schedule (D-032) -------------------------------------------------------


def _schedule_plan() -> schedule.Plan:
    settings = get_settings()
    hour, minute = schedule.parse_time(settings.schedule_time)
    repo = Path(__file__).resolve().parents[2]
    return schedule.Plan(repo=repo, enabled=settings.schedule_enabled, hour=hour, minute=minute)


def _database_up() -> bool:
    try:
        with make_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except OperationalError:
        return False


@app.command()
def daily(
    scheduled: Annotated[
        bool, typer.Option("--scheduled", help="Called by the scheduler: obey SCHEDULE_ENABLED.")
    ] = False,
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
    companies_path: Annotated[Path, typer.Option("--companies")] = DEFAULT_COMPANIES,
) -> None:
    """Everything except scoring: database up, fetch jobs (if stale), Gmail alerts, tracker."""
    settings = get_settings()
    if scheduled and not settings.schedule_enabled:
        typer.echo("schedule is off (SCHEDULE_ENABLED=false): nothing to do")
        return
    typer.echo(f"daily run {datetime.now(ZoneInfo(settings.timezone)):%Y-%m-%d %H:%M}")
    if not _database_up():
        typer.echo("database not reachable: starting it (docker compose up -d db)")
        subprocess.run(["docker", "compose", "up", "-d", "db"], check=False)  # noqa: S607
        for _ in range(30):
            if _database_up():
                break
            time.sleep(2)
        else:
            typer.echo("database still down (is Docker Desktop running?); stopping", err=True)
            raise typer.Exit(code=1)
    profile = load_profile(profile_path)
    try:
        result = run_discovery(
            settings,
            profile,
            load_boards(companies_path),
            use_ats=True,
            use_jobspy=True,
            dry_run=False,
            if_stale_hours=12,
        )
        _print_result(result)
    except Exception as exc:  # one failing step must not stop the alerts step
        typer.echo(f"fetch failed: {exc}", err=True)
    if gmail_alerts.list_accounts(settings.gmail_token_dir):
        with contextlib.suppress(typer.Exit):  # already reported (e.g. sign-in expired)
            fetch_alerts_cmd(account=None, days=None, no_fetch=False, profile_path=profile_path)
    else:
        typer.echo("gmail alerts: no account signed in (optional: job-agent gmail-login)")
    typer.echo("done. Next: claude → /hunt to score")


@app.command("schedule")
def schedule_cmd(
    action: Annotated[str, typer.Argument(help="status | sync")] = "status",
) -> None:
    """Show or apply the morning schedule set in .env (SCHEDULE_ENABLED, SCHEDULE_TIME)."""
    try:
        plan = _schedule_plan()
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    if action == "sync":
        typer.echo(schedule.sync(plan))
    elif action == "status":
        typer.echo(schedule.status(plan))
    else:
        raise typer.BadParameter("use: status | sync")


# Old name (before D-026), kept working but hidden from --help.
app.command("fetch-monid", hidden=True)(fetch_deep)


@app.command("open-tracker")
def open_tracker(
    sheet: Annotated[str, typer.Option(help="Sheet to show first.")] = "Scored",
    force: Annotated[
        bool, typer.Option("--force", help="Open even if OPEN_TRACKER_AFTER_HUNT=false.")
    ] = False,
) -> None:
    """Refresh and open the tracker (what /hunt runs at the end; obeys OPEN_TRACKER_AFTER_HUNT)."""
    settings = get_settings()
    if not (settings.open_tracker_after_hunt or force):
        typer.echo(f"tracker up to date: {settings.tracker_file} (auto-open is off)")
        return
    _write_workbook(settings.tracker_file, open_on=sheet)
    typer.echo(f"opening {settings.tracker_file} ({sheet} sheet)")
    _open_path(settings.tracker_file)


@app.command()
def rekey(profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE) -> None:
    """Recompute stored dedupe keys after the normalisation rules change (safe to re-run)."""
    profile = load_profile(profile_path)
    with session_scope(make_engine()) as session:
        changed, conflicts = JobRepository(session, list(profile.targets.locations)).rekey()
    typer.echo(f"rekey: {changed} keys updated, {len(conflicts)} possible duplicates left as is")
    for c in conflicts:
        typer.echo(f"  {c}")


@app.command()
def refilter(
    days: int = typer.Option(
        7, min=1, max=365, help="Re-apply rules to the last N days of raw data."
    ),
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
) -> None:
    """Re-apply current filter rules to saved raw snapshots (no fetching)."""
    _print_result(run_refilter(get_settings(), load_profile(profile_path), days=days))


# --- triage --------------------------------------------------------------------------------


def _job_columns(table: Table) -> None:
    table.add_column("Pre", justify="right", no_wrap=True)
    table.add_column("Company", max_width=24, overflow="ellipsis", no_wrap=True)
    table.add_column("Role", max_width=46, overflow="ellipsis", no_wrap=True)
    table.add_column("Location", max_width=20, overflow="ellipsis", no_wrap=True)
    table.add_column("Found on", max_width=16, overflow="ellipsis", no_wrap=True)
    table.add_column("Posted", no_wrap=True)
    table.add_column("Link", no_wrap=True)


def _job_row(table: Table, j: JobRow) -> None:
    sources = ", ".join(sorted({s.source.value for s in j.sightings}))
    posted = f"{j.posted_at:%d %b}" if j.posted_at else "-"
    link = ui.link_text(j.apply_url, "apply") if j.apply_url else ui.link_text(j.url, "listing")
    table.add_row(
        str(j.id),
        ui.prescore_text(j.prescore),
        j.company.name,
        j.title,
        j.location or "",
        sources,
        posted,
        link,
    )


@app.command()
def pending(
    limit: int = typer.Option(15, min=1, max=100, help="How many jobs to list."),
    as_json: bool = typer.Option(False, "--json", help="Full JSON (with descriptions) for /hunt."),
    source: Annotated[
        JobSource | None,
        typer.Option("--source", help="Only jobs seen on this source (e.g. monid for /deep-hunt)."),
    ] = None,
) -> None:
    """Active jobs not yet scored, best pre-score first."""
    with session_scope(make_engine()) as session:
        jobs = pending_jobs(session, limit, source)
        total = pending_count(session, source)
        if as_json:
            view = _pay_view()
            payload = {
                "pending_total": total,
                "jobs": [job_to_dict(j, pay_view=view) for j in jobs],
            }
            typer.echo(json.dumps(payload, ensure_ascii=False, indent=1))
            return
        where = f" from {source.value}" if source else ""
        table = ui.jobs_table(
            f"{total} jobs waiting to be scored{where}",
            caption=f"showing {len(jobs)} · best pre-score first · score them with /hunt",
        )
        _job_columns(table)
        for j in jobs:
            _job_row(table, j)
        ui.print_table(table)


@app.command()
def jobs(
    limit: int = typer.Option(30, min=1, max=500, help="How many jobs to list."),
    which: Annotated[
        str, typer.Option("--only", help="all | scored | unscored", case_sensitive=False)
    ] = "all",
    as_json: bool = typer.Option(False, "--json", help="Machine-readable (for /apply)."),
) -> None:
    """Open jobs you haven't applied to: scored first, then unscored by pre-score. Pick an ID."""
    which = which.lower()
    if which not in ("all", "scored", "unscored"):
        typer.echo("--only must be all, scored or unscored", err=True)
        raise typer.Exit(code=2)
    with session_scope(make_engine()) as session:
        found, total = open_jobs(session, limit, which)
        if as_json:
            rows: list[dict[str, object]] = []
            for j in found:
                e = j.evaluations[-1] if j.evaluations else None
                rows.append(
                    {
                        **job_to_dict(j, full=False, pay_view=_pay_view()),
                        "score": e.score if e else None,
                        "level": e.match_level.value if e else None,
                        "how_to_apply": how_to_apply(j.apply_url or j.url),
                    }
                )
            payload = {"total": total, "jobs": rows}
            typer.echo(json.dumps(payload, ensure_ascii=False, indent=1, default=str))
            return
        table = ui.jobs_table(
            f"{total} open jobs you haven't applied to",
            caption=f"showing {len(found)} · scored first, then by pre-score · "
            "apply: job-agent fill <ID> (forms) or apply <ID>",
        )
        table.add_column("Score", justify="right", no_wrap=True)
        table.add_column("Company", max_width=22, overflow="ellipsis", no_wrap=True)
        table.add_column("Role", max_width=42, overflow="ellipsis", no_wrap=True)
        table.add_column("Location", max_width=18, overflow="ellipsis", no_wrap=True)
        table.add_column("How to apply", max_width=28, overflow="ellipsis", no_wrap=True)
        table.add_column("Link", no_wrap=True)
        for j in found:
            e = j.evaluations[-1] if j.evaluations else None
            score = (
                ui.score_text(e.score, e.match_level.value)
                if e
                else Text(f"pre {j.prescore if j.prescore is not None else '-'}", style="dim")
            )
            link = j.apply_url or j.url
            table.add_row(
                str(j.id),
                score,
                j.company.name,
                j.title,
                j.location or "",
                how_to_apply(link),
                ui.link_text(link, "open"),
            )
        ui.print_table(table)


def low_pay_problem(
    session: Session,
    job_id: int,
    score_in: ScoreIn,
    minimum: Pay | None,
    rates: dict[str, float] | None = None,
) -> str | None:
    """D-027: stated pay below the minimum must be listed as a blocker (caps the score at 49)."""
    job = session.get(JobRow, job_id)
    pay = job.pay() if job is not None else None
    if pay is None or minimum is None or not pay_below_minimum(pay, minimum, rates):
        return None
    if score_in.blockers:
        return None
    shown = describe(pay, minimum.currency, rates or {})
    return (
        f"stated pay {shown} is below your minimum "
        f"{minimum.label()}: add it to `blockers` (the score is then capped at 49)"
    )


@app.command("save-score")
def save_score(
    job_id: Annotated[int, typer.Argument(help="Job id from `pending`.")],
    file: Annotated[Path, typer.Option("--file", "-f", help="score JSON; '-' reads stdin.")],
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
) -> None:
    """Validate a /hunt score (schema + rubric arithmetic) and save it."""
    raw = sys.stdin.read() if str(file) == "-" else file.read_text(encoding="utf-8")
    profile = load_profile(profile_path)
    try:
        score_in = ScoreIn.model_validate_json(raw)
        level = resolve_level(score_in, profile.triage)
    except ValueError as exc:
        typer.echo(f"invalid score: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    with session_scope(make_engine()) as session:
        problem = low_pay_problem(
            session, job_id, score_in, profile.targets.minimum_pay(), profile.targets.pay_rates
        )
        if problem:
            typer.echo(f"invalid score: {problem}", err=True)
            raise typer.Exit(code=2)
        try:
            save_evaluation(
                session,
                job_id,
                score=score_in.score,
                level=level,
                breakdown=score_in.breakdown.model_dump(),
                must_haves_met=score_in.must_haves_met,
                gaps=score_in.gaps,
                blockers=score_in.blockers,
                dominant_stack=score_in.dominant_stack,
                reasoning=score_in.reasoning,
            )
        except LookupError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
    typer.echo(f"saved job #{job_id}: {score_in.score} ({level.value})")


@app.command()
def show(
    job_id: int = typer.Argument(..., help="Job id."),
    as_json: Annotated[
        bool, typer.Option("--json", help="Full job as JSON, incl. description (skills).")
    ] = False,
) -> None:
    """Full details of one job: posting, sources, scores, application status."""
    with session_scope(make_engine()) as session:
        job = job_detail(session, job_id)
        if job is None:
            typer.echo(f"no job with id {job_id}", err=True)
            raise typer.Exit(code=1)
        if as_json:
            typer.echo(
                json.dumps(job_to_dict(job, pay_view=_pay_view()), ensure_ascii=False, indent=1)
            )
            return
        d = job_to_dict(job, full=False)
        status = job.application.status.value if job.application else "discovered"
        exp_min, exp_max = d["experience_min_years"], d["experience_max_years"]
        experience = "not stated" if exp_min is None else f"{exp_min}-{exp_max or '?'} years"
        rows: list[tuple[str, str | Text]] = [
            ("Company", str(d["company"])),
            ("Location", str(d["location"] or "-")),
            ("Status", ui.status_text(status) if job.is_active else Text("inactive", "dim")),
            ("Pre-score", ui.prescore_text(job.prescore)),
            ("Experience", experience),
            ("Stacks", ", ".join(job.stack_tags) or "-"),
            ("Pay", _pay_view().describe(job.pay()) or "not stated"),
            ("Found on", ", ".join(map(str, d["sources"]))),
            ("Posted", f"{job.posted_at:%Y-%m-%d}" if job.posted_at else "-"),
            ("Listing", ui.link_text(job.url, job.url)),
            ("Apply", ui.link_text(job.apply_url, job.apply_url or "")),
        ]
        ui.key_values(f"#{job.id} {job.title}", rows)
        for e in job.evaluations:
            parts = " · ".join(f"{k} {v}" for k, v in (e.breakdown or {}).items())
            score_rows: list[tuple[str, str | Text]] = [
                ("Score", ui.score_text(e.score, e.match_level.value)),
                ("Level", Text(e.match_level.value, ui.LEVEL_STYLE.get(e.match_level.value, ""))),
                ("Breakdown", parts or "-"),
                ("Gaps", ", ".join(e.gaps) or "-"),
                ("Blockers", Text(", ".join(e.blockers), "red") if e.blockers else "-"),
                ("Why", e.reasoning or "-"),
            ]
            ui.key_values(f"Score on {e.created_at:%Y-%m-%d}", score_rows)


@app.command()
def gaps(days: int = typer.Option(7, min=1, max=365, help="Look back N days.")) -> None:
    """Most frequent missing skills and blockers across recent scores."""
    with session_scope(make_engine()) as session:
        report = gap_report(session, days)
    typer.echo(f"scored jobs in last {days} days: {report.scored}")
    if not report.scored:
        return
    for title, items in (
        ("Most requested skills you are missing", report.gaps),
        ("Most common blockers", report.blockers),
    ):
        if not items:
            continue
        table = Table(title=title, title_justify="left", header_style="bold")
        table.add_column("Jobs", justify="right")
        table.add_column("Skill / blocker")
        for name, n in items:
            table.add_row(str(n), name)
        ui.print_table(table)


# --- applying (D-006: the user submits; these commands prepare and record) ----------------


def _reveal(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/open", "-R", str(path)], check=False)  # noqa: S603


def _open_path(path: Path) -> None:
    """Open a file with the default app (Excel/Numbers); elsewhere just print where it is."""
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/open", str(path)], check=False)  # noqa: S603
    else:
        typer.echo(f"open it: {path.resolve()}")


@app.command("apply")
def apply_cmd(
    job_id: Annotated[int, typer.Argument(help="Job id.")],
    resume: Annotated[
        str | None, typer.Option("--resume", help="Force a version (main / fullstack).")
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Don't open the browser or Finder.")
    ] = False,
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
    facts_path: Annotated[Path, typer.Option("--facts")] = DEFAULT_FACTS,
) -> None:
    """Prepare an application: resume copy named for the company, link, answers. Never submits."""
    settings = get_settings()
    profile = load_profile(profile_path)
    try:
        with session_scope(make_engine()) as session:
            plan = prepare_application(
                session,
                job_id,
                profile,
                load_facts(facts_path),
                settings.output_dir,
                version_name=resume,
            )
    except (LookupError, ValueError, ResumeCheckError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc

    scored = f"{plan.score} ({plan.level})" if plan.score is not None else "not scored"
    typer.echo(f"#{plan.job_id} {plan.title} - {plan.company} | {scored}")
    typer.echo(f"apply via: {plan.channel}")
    typer.echo(f"link: {plan.link}")
    typer.echo(f"resume ({plan.version}): {plan.resume_path}")
    for w in plan.warnings:
        typer.echo(f"warning: {w}")
    typer.echo("answers for the form:")
    for q, a in plan.answers:
        if q == "Worked here before":  # this company's answer (past employers -> Yes)
            a = plan.worked_here or "ASK"
        typer.echo(f"  {q:<20} {a}")
    typer.echo(f"  {'How did you hear':<20} {plan.heard_from or 'ASK'}")
    if plan.missing:
        typer.echo(f"fill these in private/facts.yaml: {', '.join(plan.missing)}")
    out = settings.output_dir
    typer.echo(f"cover letter (if a form asks): draft it to {cover_letter_path(out, plan.job_id)}")
    typer.echo(
        f"company questions: `fill {plan.job_id} --dry-run` saves them to "
        f"{questions_path(out, plan.job_id)}; approved answers go in "
        f"{answers_path(out, plan.job_id)}"
    )
    typer.echo(f"after you submit: job-agent done {plan.job_id} [--ref <confirmation>]")
    if not no_open:
        webbrowser.open(plan.link)
        _reveal(plan.resume_path)


@app.command()
def done(
    job_id: Annotated[int, typer.Argument(help="Job id you submitted.")],
    ref: Annotated[str | None, typer.Option("--ref", help="Confirmation / reference id.")] = None,
) -> None:
    """Record that YOU submitted the application (sets follow-up in 7 days)."""
    try:
        with session_scope(make_engine()) as session:
            app_row = mark_applied(session, job_id, ref, datetime.now(UTC))
            follow = app_row.follow_up_on
    except (LookupError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"job #{job_id} marked applied; follow up on {follow}")


@app.command()
def skip(
    job_id: Annotated[int, typer.Argument(help="Job id.")],
    reason: Annotated[str | None, typer.Option("--reason")] = None,
) -> None:
    """Hide a job from the queue (kept, not deleted)."""
    try:
        with session_scope(make_engine()) as session:
            skip_job(session, job_id, reason)
    except LookupError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"job #{job_id} skipped")


@app.command()
def mark(
    job_id: Annotated[int, typer.Argument(help="Job id.")],
    outcome: Annotated[str, typer.Argument(help="interview | rejected")],
    note: Annotated[str | None, typer.Option("--note")] = None,
) -> None:
    """Record an outcome for an application you submitted."""
    try:
        with session_scope(make_engine()) as session:
            mark_outcome(session, job_id, outcome, note)
    except (LookupError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"job #{job_id} marked {outcome}")


@app.command()
def tracker() -> None:
    """Your applications grouped by status, with follow-up dates."""
    with session_scope(make_engine()) as session:
        rows = list_applications(session)
        if not rows:
            typer.echo("no applications yet")
            return
        order = ["interview", "applied", "resume_tailored", "evaluated", "rejected", "discovered"]
        today = datetime.now(UTC).date()

        def rank(pair: tuple[Application, JobRow]) -> tuple[int, int]:
            status = pair[0].status.value
            return (order.index(status) if status in order else 99, pair[1].id)

        counts: dict[str, int] = {}
        for app_row, _ in rows:
            counts[app_row.status.value] = counts.get(app_row.status.value, 0) + 1
        summary = " · ".join(f"{s.replace('_', ' ')} {counts[s]}" for s in order if s in counts)
        table = ui.jobs_table(f"Applications ({len(rows)})", caption=summary)
        table.add_column("Status", no_wrap=True)
        table.add_column("Score", justify="right", no_wrap=True)
        table.add_column("Company", max_width=24, overflow="ellipsis", no_wrap=True)
        table.add_column("Role", max_width=44, overflow="ellipsis", no_wrap=True)
        table.add_column("Resume", no_wrap=True)
        table.add_column("Applied", no_wrap=True)
        table.add_column("Follow up", no_wrap=True)
        for app_row, job in sorted(rows, key=rank):
            latest = job.evaluations[-1] if job.evaluations else None
            table.add_row(
                str(job.id),
                ui.status_text(app_row.status.value),
                ui.score_text(
                    latest.score if latest else None, latest.match_level.value if latest else None
                ),
                job.company.name,
                job.title,
                app_row.variant or "-",
                f"{app_row.applied_at:%d %b}" if app_row.applied_at else "-",
                ui.follow_up_text(app_row.follow_up_on, app_row.status.value, today),
            )
        ui.print_table(table)


@app.command("import")
def import_cmd(
    urls: Annotated[list[str] | None, typer.Argument(help="Job links (or use --file).")] = None,
    file: Annotated[
        Path | None, typer.Option("--file", "-f", help="Lines: url [| title | company | location]")
    ] = None,
    source: Annotated[
        str, typer.Option(help="alert (from alert emails, /hunt) or manual (your own links).")
    ] = "manual",
    force: Annotated[
        bool, typer.Option("--force", help="Keep jobs even if they fail the filters.")
    ] = False,
    no_fetch: Annotated[
        bool, typer.Option("--no-fetch", help="Don't contact LinkedIn for descriptions.")
    ] = False,
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
) -> None:
    """Add jobs from links: alert emails (/hunt) or links you found yourself."""
    if source not in {"alert", "manual"}:
        raise typer.BadParameter("source must be 'alert' or 'manual'")
    text = "\n".join(urls or [])
    if file:
        text += "\n" + file.read_text(encoding="utf-8")
    lines = parse_lines(text)
    if not lines:
        typer.echo("no links to import")
        raise typer.Exit(code=1)
    settings = get_settings()
    job_source = JobSource.GMAIL_ALERT if source == "alert" else JobSource.MANUAL
    if no_fetch:
        built = build_jobs(lines, job_source, None)
    else:
        with make_client(settings.http_timeout_s) as client:
            built = build_jobs(lines, job_source, client)
    result = run_import(
        settings,
        load_profile(profile_path),
        built.jobs,
        mode=f"import:{source}",
        force=force,
        errors=built.errors,
    )
    _print_result(result)


FILLABLE = ("Greenhouse", "Lever", "Ashby")


@app.command()
def fill(
    job_id: Annotated[int, typer.Argument(help="Job id.")],
    resume: Annotated[
        str | None, typer.Option("--resume", help="Force a version (main / fullstack).")
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Headless: fill, print the report, close. No prompts."),
    ] = False,
    no_prompt: Annotated[
        bool,
        typer.Option(
            "--no-prompt",
            help="For Claude / scripts: keep Chrome open until you close the form tab, then "
            "exit without questions (record it with `done <id>`).",
        ),
    ] = False,
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
    facts_path: Annotated[Path, typer.Option("--facts")] = DEFAULT_FACTS,
    voluntary_path: Annotated[Path, typer.Option("--voluntary")] = DEFAULT_VOLUNTARY,
) -> None:
    """Open the application form in Chrome and fill what's known. YOU review and submit.

    Exit code 3: the link is not a Greenhouse/Lever/Ashby form (apply manually via `apply`)."""
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    settings = get_settings()
    profile = load_profile(profile_path)
    facts = load_facts(facts_path)
    # Check the link first: a job-site link must not leave a "prepared" record behind.
    with session_scope(make_engine()) as session:
        found = job_detail(session, job_id)
        link = (found.apply_url or found.url) if found else None
    if link is None:
        typer.echo(f"no job with id {job_id}", err=True)
        raise typer.Exit(code=1)
    if not application_channel(link).startswith(FILLABLE):
        typer.echo(f"not a fillable ATS form ({application_channel(link)}); use `apply {job_id}`")
        raise typer.Exit(code=EXIT_NOT_FILLABLE)
    try:
        with session_scope(make_engine()) as session:
            plan = prepare_application(
                session, job_id, profile, facts, settings.output_dir, version_name=resume
            )
    except (LookupError, ValueError, ResumeCheckError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    out = settings.output_dir
    legacy_cover = plan.resume_path.with_name(plan.resume_path.stem + "_cover_letter.txt")
    cover_path = next(
        (p for p in (cover_letter_path(out, job_id), legacy_cover) if p.exists()), None
    )
    cover = cover_path.read_text(encoding="utf-8") if cover_path else None
    try:
        answers = load_answers(answers_path(out, job_id))
    except (ValueError, yaml.YAMLError) as exc:
        typer.echo(f"answers file is invalid: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    extra = {"heard_from": plan.heard_from, "worked_here": plan.worked_here}
    try:
        voluntary = load_voluntary(voluntary_path)
    except (ValueError, yaml.YAMLError) as exc:
        typer.echo(f"{voluntary_path} is invalid: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"opening {plan.company} - {plan.title} ({plan.channel.split()[0]})")
    try:
        with sync_playwright() as pw:
            # Own persistent profile (git-ignored): a returning browser gets fewer CAPTCHAs.
            # Chrome allows one window per profile at a time.
            profile_dir = settings.browser_profile_dir
            profile_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            browser = pw.chromium.launch_persistent_context(
                profile_dir, channel="chrome", headless=dry_run, no_viewport=True
            )
            page = browser.pages[0] if browser.pages else browser.new_page()
            page.goto(plan.link, wait_until="load", timeout=60_000)
            # Some boards never go network-idle (analytics); it's only a best effort.
            with contextlib.suppress(PlaywrightTimeout):
                page.wait_for_load_state("networkidle", timeout=8_000)
            page.wait_for_selector("input, textarea", timeout=20_000)
            report = fill_form(
                page,
                facts,
                plan.resume_path,
                cover,
                extra=extra,
                answers=answers,
                voluntary=voluntary,
            )
            typer.echo(f"filled {len(report.filled)} fields, uploaded {len(report.uploaded)}:")
            for line in report.filled + report.uploaded:
                typer.echo(f"  ok   {line}")
            for line in report.needs_you:
                typer.echo(f"  YOU  {line}")
            for line in report.voluntary:
                typer.echo(f"  YOU  voluntary (never filled): {line}")
            qfile = questions_path(out, job_id)
            if report.questions:
                n = save_questions(
                    qfile, job_id, plan.company, plan.title, plan.link, report.questions
                )
                typer.echo(f"  {n} unanswered question(s) saved to {qfile}")
                typer.echo(
                    "  ask Claude to draft answers; approved ones go in "
                    f"{answers_path(out, job_id)} and the next `fill` uses them"
                )
            elif qfile.exists():
                qfile.unlink()  # everything is answered now
            if plan.missing:
                typer.echo(f"  (facts still ASK: {', '.join(plan.missing)})")
            if dry_run:
                browser.close()
                typer.echo("dry run: browser closed, nothing submitted, nothing recorded")
                return
            if no_prompt:
                typer.echo("\nReview and submit in the browser. Nothing was submitted for you.")
                typer.echo("Close the form tab when you're finished.")
                sys.stdout.flush()
                with contextlib.suppress(PlaywrightError):  # closed the whole window: also fine
                    page.wait_for_event("close", timeout=0)
                with contextlib.suppress(PlaywrightError):
                    browser.close()
                typer.echo(f"form closed. If you submitted: job-agent done {job_id}")
                return
            typer.echo("\nReview everything in the browser. Nothing was submitted.")
            typer.echo("Submit there yourself if you're happy, then come back here.")
            input("Press Enter to close the browser... ")
            browser.close()
    except PlaywrightError as exc:
        typer.echo(f"browser error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    if typer.confirm("Did you submit the application?", default=False):
        ref = typer.prompt(
            "Confirmation/reference id (blank if none)", default="", show_default=False
        )
        with session_scope(make_engine()) as session:
            row = mark_applied(session, job_id, ref or None, datetime.now(UTC))
            typer.echo(f"recorded as applied; follow up on {row.follow_up_on}")
    else:
        typer.echo(f"not recorded as applied (run `job-agent done {job_id}` later if you submit)")


# --- reporting ------------------------------------------------------------------------------


@app.command()
def report(
    hours: Annotated[int, typer.Option(min=1, max=24 * 30, help="Period to summarise.")] = 24,
    profile_path: Annotated[Path, typer.Option("--profile")] = DEFAULT_PROFILE,
    facts_path: Annotated[Path, typer.Option("--facts")] = DEFAULT_FACTS,
) -> None:
    """Summary: discovered, scored, prepared, applied, top 5, blockers (saved under private/)."""
    settings = get_settings()
    today = datetime.now(ZoneInfo(settings.timezone)).date()
    with session_scope(make_engine()) as session:
        rep = build_report(session, load_profile(profile_path), load_facts(facts_path), hours)
        text = render_markdown(rep, hours, today)
    out = settings.private_dir / "reports" / f"{today.isoformat()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    typer.echo(text)
    typer.echo(f"saved: {out}")


@app.command()
def export(
    output: Annotated[Path | None, typer.Option("--output", "-o", help="Output path.")] = None,
    as_csv: Annotated[bool, typer.Option("--csv", help="Plain CSV instead of Excel.")] = False,
    open_file: Annotated[bool, typer.Option("--open", help="Open the file when done.")] = False,
) -> None:
    """Write the tracker workbook (private/output/job-tracker.xlsx) or a plain CSV.

    The workbook is also refreshed automatically after every command that changes the tracker.
    """
    settings = get_settings()
    if as_csv:
        path = output or settings.tracker_file.with_suffix(".csv")
        with session_scope(make_engine()) as session:
            tz = ZoneInfo(settings.timezone)
            typer.echo(f"exported {export_csv(session, path, tz)} jobs to {path}")
    else:
        path = output or settings.tracker_file
        counts = _write_workbook(path)
        parts = ", ".join(f"{name} {n}" for name, n in counts.items())
        typer.echo(f"exported to {path}  ({parts})")
    if open_file:
        _open_path(path)
