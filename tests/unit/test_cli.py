from pathlib import Path

from typer.testing import CliRunner

from job_agent import __version__
from job_agent.cli import app

runner = CliRunner()
EXAMPLE = Path(__file__).parents[2] / "config" / "profile.example.yaml"


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def _profile_with_resumes(tmp_path: Path, create: bool) -> Path:
    text = EXAMPLE.read_text(encoding="utf-8")
    for name in ("fullstack", "main"):
        target = tmp_path / f"{name}.html"
        if create:
            target.write_text("<h1>x</h1>")
        text = text.replace(f"private/resumes/{name}.html", str(target))
    path = tmp_path / "profile.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _check(tmp_path: Path, profile: Path) -> tuple[int, str]:
    result = runner.invoke(
        app,
        [
            "check-config",
            "--profile", str(profile),
            "--facts", str(tmp_path / "no-facts.yaml"),
            "--companies", str(tmp_path / "no-companies.yaml"),
        ],
    )  # fmt: skip
    return result.exit_code, result.output


def test_check_config_reports_files_and_optional_keys(tmp_path: Path) -> None:
    code, out = _check(tmp_path, _profile_with_resumes(tmp_path, create=True))
    assert code == 0
    assert "ok       profile" in out
    assert "resume 'main'" in out
    assert "missing  facts" in out  # missing facts / companies are reported, not fatal
    assert "TELEGRAM_BOT_TOKEN" in out  # status depends on the developer's real .env


def test_check_config_fails_when_a_resume_is_missing(tmp_path: Path) -> None:
    code, out = _check(tmp_path, _profile_with_resumes(tmp_path, create=False))
    assert code == 1
    assert "missing  resume 'main'" in out


def test_check_config_fails_on_invalid_profile(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("candidate: {}\n", encoding="utf-8")
    code, out = _check(tmp_path, bad)
    assert code == 1
    assert "failed   profile" in out


def _monid_stale_arg(monkeypatch: object, args: list[str]) -> object:
    """Run fetch-deep with run_monid stubbed out; return the if_stale_hours it received."""
    import pytest

    from job_agent import cli
    from job_agent.pipeline.discover import DiscoveryResult

    seen: dict[str, object] = {}

    def fake_run_monid(*_: object, dry_run: bool, if_stale_hours: float | None) -> DiscoveryResult:
        seen["if_stale"] = if_stale_hours
        return DiscoveryResult(monid_balance_usd=1.0)

    mp: pytest.MonkeyPatch = monkeypatch  # type: ignore[assignment]
    mp.setattr(cli, "run_monid", fake_run_monid)
    result = runner.invoke(app, ["fetch-deep", "--profile", str(EXAMPLE), "--show", "0", *args])
    assert result.exit_code == 0, result.output
    return seen["if_stale"]


def test_fetch_deep_skips_recent_runs_by_default(monkeypatch: object) -> None:
    # Running fetch-deep after /deep-hunt (or twice) must not charge twice.
    assert _monid_stale_arg(monkeypatch, []) == 12.0


def test_fetch_deep_force_fetches_again(monkeypatch: object) -> None:
    assert _monid_stale_arg(monkeypatch, ["--force"]) is None


def _with_refresh(monkeypatch: object, fail: bool = False) -> list[object]:
    """Enable auto-refresh, but record calls instead of touching the database or files."""
    import pytest

    from job_agent import cli
    from job_agent.config import get_settings
    from job_agent.pipeline.discover import DiscoveryResult

    mp: pytest.MonkeyPatch = monkeypatch  # type: ignore[assignment]
    mp.setenv("AUTO_EXPORT", "true")
    get_settings.cache_clear()
    calls: list[object] = []

    def fake_write(path: Path) -> dict[str, int]:
        calls.append(path)
        if fail:
            raise OSError("disk full")
        return {}

    mp.setattr(cli, "_write_workbook", fake_write)
    mp.setattr(cli, "run_monid", lambda *_a, **_k: DiscoveryResult(monid_balance_usd=1.0))
    return calls


def test_workbook_refreshes_after_a_command_that_changes_data(monkeypatch: object) -> None:
    calls = _with_refresh(monkeypatch)
    result = runner.invoke(app, ["fetch-deep", "--profile", str(EXAMPLE), "--show", "0"])
    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    assert "tracker updated" in result.output


def test_read_only_commands_do_not_refresh(monkeypatch: object) -> None:
    calls = _with_refresh(monkeypatch)
    assert runner.invoke(app, ["version"]).exit_code == 0
    assert calls == []


def test_refresh_failure_does_not_fail_the_command(monkeypatch: object) -> None:
    calls = _with_refresh(monkeypatch, fail=True)
    result = runner.invoke(app, ["fetch-deep", "--profile", str(EXAMPLE), "--show", "0"])
    assert result.exit_code == 0
    assert len(calls) == 1
    assert "could not refresh" in result.output


def test_old_fetch_monid_name_still_works(monkeypatch: object) -> None:
    import pytest

    from job_agent import cli
    from job_agent.pipeline.discover import DiscoveryResult

    mp: pytest.MonkeyPatch = monkeypatch  # type: ignore[assignment]
    mp.setattr(cli, "run_monid", lambda *_a, **_k: DiscoveryResult(monid_balance_usd=1.0))
    args = ["fetch-monid", "--profile", str(EXAMPLE), "--show", "0"]
    assert runner.invoke(app, args).exit_code == 0
    assert "fetch-monid" not in runner.invoke(app, ["--help"]).output  # hidden alias


def test_fill_refuses_job_site_links_before_preparing_anything(monkeypatch: object) -> None:
    # Regression: fill used to create a "prepared" application + resume copy, then refuse.
    import contextlib
    from types import SimpleNamespace

    import pytest

    from job_agent import cli

    mp: pytest.MonkeyPatch = monkeypatch  # type: ignore[assignment]
    job = SimpleNamespace(apply_url=None, url="https://wellfound.com/jobs/1-backend")
    mp.setattr(cli, "make_engine", lambda *_a, **_k: None)
    mp.setattr(cli, "session_scope", lambda _e: contextlib.nullcontext(None))
    mp.setattr(cli, "job_detail", lambda _s, _id: job)

    def must_not_prepare(*_a: object, **_k: object) -> None:
        raise AssertionError("prepare_application must not run for a job-site link")

    mp.setattr(cli, "prepare_application", must_not_prepare)
    facts = EXAMPLE.with_name("facts.example.yaml")
    args = ["fill", "345", "--dry-run", "--profile", str(EXAMPLE), "--facts", str(facts)]
    result = runner.invoke(app, args)
    assert result.exit_code == 3  # EXIT_NOT_FILLABLE: scripts fall back to `apply`
    assert "Wellfound job site" in result.output


def test_save_score_requires_a_blocker_for_low_pay(monkeypatch: object) -> None:
    import contextlib
    from types import SimpleNamespace

    import pytest

    from job_agent import cli

    mp: pytest.MonkeyPatch = monkeypatch  # type: ignore[assignment]
    from job_agent.pipeline.pay import Pay

    job = SimpleNamespace(pay=lambda: Pay(180_000, 240_000, "INR"))
    session = SimpleNamespace(get=lambda _model, _id: job)
    mp.setattr(cli, "make_engine", lambda *_a, **_k: None)
    mp.setattr(cli, "session_scope", lambda _e: contextlib.nullcontext(session))
    saved: list[int] = []
    mp.setattr(cli, "save_evaluation", lambda _s, job_id, **_k: saved.append(job_id))

    profile = _profile_with_min_pay(10)
    no_blocker = (
        '{"breakdown":{"stack":20,"must_haves":30,"experience":20,"role":16,"location":10},'
        '"score":96,"reasoning":"everything matches but pay is low"}'
    )
    result = runner.invoke(app, ["save-score", "796", "-f", "-", "--profile", str(profile)],
                           input=no_blocker)  # fmt: skip
    assert result.exit_code == 2
    assert "below your minimum 10 LPA" in result.output
    assert saved == []

    with_blocker = (
        '{"breakdown":{"stack":20,"must_haves":30,"experience":20,"role":16,"location":10},'
        '"score":49,"blockers":["pay 1.8-2.4 LPA below minimum"],'
        '"reasoning":"everything matches but pay is low"}'
    )
    result = runner.invoke(app, ["save-score", "796", "-f", "-", "--profile", str(profile)],
                           input=with_blocker)  # fmt: skip
    assert result.exit_code == 0, result.output
    assert saved == [796]


def _profile_with_min_pay(min_pay: float) -> Path:
    import tempfile

    text = EXAMPLE.read_text(encoding="utf-8").replace("min_pay: null", f'min_pay: "{min_pay} LPA"')
    path = Path(tempfile.mkdtemp()) / "profile.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_check_config_shows_the_minimum_pay_and_currency(tmp_path: Path) -> None:
    path = _profile_with_resumes(tmp_path, create=True)
    text = path.read_text(encoding="utf-8").replace("min_pay: null", 'min_pay: "€60,000 per year"')
    path.write_text(text, encoding="utf-8")
    _, output = _check(tmp_path, path)
    assert "minimum pay €60k/yr (EUR)" in output


def test_open_tracker_obeys_the_toggle(monkeypatch: object) -> None:
    import pytest

    from job_agent import cli
    from job_agent.config import get_settings

    mp: pytest.MonkeyPatch = monkeypatch  # type: ignore[assignment]
    opened: list[object] = []
    written: list[object] = []
    mp.setattr(cli, "_open_path", opened.append)

    def fake_write(path: object, open_on: object = None) -> dict[str, int]:
        written.append(open_on)
        return {}

    mp.setattr(cli, "_write_workbook", fake_write)

    mp.setenv("OPEN_TRACKER_AFTER_HUNT", "false")
    get_settings.cache_clear()
    result = runner.invoke(app, ["open-tracker"])
    assert "auto-open is off" in result.output
    assert opened == []

    assert runner.invoke(app, ["open-tracker", "--force"]).exit_code == 0  # explicit request
    assert len(opened) == 1

    mp.setenv("OPEN_TRACKER_AFTER_HUNT", "true")
    get_settings.cache_clear()
    assert runner.invoke(app, ["open-tracker"]).exit_code == 0
    assert len(opened) == 2
    assert written[-1] == "Scored"
