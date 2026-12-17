"""Optional morning schedule (D-032): the toggle, the launchd file, sync and the daily guard."""

import plistlib
from pathlib import Path

import pytest

from job_agent import schedule
from job_agent.schedule import Plan, parse_time, plist_bytes


def test_parse_time() -> None:
    assert parse_time("08:30") == (8, 30)
    assert parse_time(" 7:05 ") == (7, 5)
    for bad in ("8.30", "25:00", "08:60", "morning", "8"):
        with pytest.raises(ValueError, match="SCHEDULE_TIME"):
            parse_time(bad)


def test_plist_runs_daily_scheduled_at_the_set_time(tmp_path: Path) -> None:
    plan = Plan(repo=tmp_path, enabled=True, hour=8, minute=30)
    doc = plistlib.loads(plist_bytes(plan, "/usr/local/bin/uv"))
    assert doc["StartCalendarInterval"] == {"Hour": 8, "Minute": 30}
    assert doc["ProgramArguments"][-3:] == ["job-agent", "daily", "--scheduled"]
    assert doc["WorkingDirectory"] == str(tmp_path)
    assert doc["StandardOutPath"].endswith("private/logs/daily.log")
    assert doc["Label"].startswith("com.job-agent.daily.")


def test_each_repo_copy_gets_its_own_agent(tmp_path: Path) -> None:
    a = Plan(repo=tmp_path / "me", enabled=True, hour=8, minute=0)
    b = Plan(repo=tmp_path / "friend", enabled=True, hour=8, minute=0)
    assert a.label != b.label


@pytest.mark.skipif(not hasattr(__import__("os"), "getuid"), reason="POSIX only")
def test_sync_installs_updates_and_removes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schedule, "LAUNCH_AGENTS", tmp_path / "LaunchAgents")
    monkeypatch.setattr("sys.platform", "darwin")
    calls: list[list[str]] = []

    def runner(cmd: object) -> int:
        calls.append(list(cmd))  # type: ignore[call-overload]
        return 0

    repo = tmp_path / "repo"
    on = Plan(repo=repo, enabled=True, hour=8, minute=30)
    assert "every day at 08:30" in schedule.sync(on, runner, uv="/bin/uv")
    assert on.plist_path.is_file()
    assert any(c[:2] == ["launchctl", "bootstrap"] for c in calls)
    assert "already installed" in schedule.sync(on, runner, uv="/bin/uv")  # idempotent

    later = Plan(repo=repo, enabled=True, hour=9, minute=0)  # time changed in .env
    assert "09:00" in schedule.sync(later, runner, uv="/bin/uv")
    assert plistlib.loads(later.plist_path.read_bytes())["StartCalendarInterval"]["Hour"] == 9

    off = Plan(repo=repo, enabled=False, hour=9, minute=0)
    assert "turned off" in schedule.sync(off, runner, uv="/bin/uv")
    assert not off.plist_path.exists()
    assert "nothing installed" in schedule.sync(off, runner, uv="/bin/uv")


def test_scheduled_daily_does_nothing_when_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from job_agent.cli import app
    from job_agent.config import get_settings

    monkeypatch.setenv("SCHEDULE_ENABLED", "false")
    get_settings.cache_clear()
    result = CliRunner().invoke(app, ["daily", "--scheduled"])
    assert result.exit_code == 0
    assert "schedule is off" in result.output
