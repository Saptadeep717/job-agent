"""Optional morning run (D-032): a toggle in `.env`, applied to the macOS scheduler (launchd).

    SCHEDULE_ENABLED=true|false     SCHEDULE_TIME=08:30

`job-agent schedule sync` (also run by ./scripts/start.sh) installs, updates or removes the
launchd agent to match. The scheduled command is `job-agent daily --scheduled`, which re-checks
SCHEDULE_ENABLED and exits at once when it is false — so turning it off works immediately.
launchd runs a missed job when the Mac wakes. Scoring (/hunt) is not scheduled.
"""

import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

LAUNCH_AGENTS = Path.home() / "Library" / "LaunchAgents"
# PATH for the scheduled run: launchd starts with a minimal PATH (uv, docker live elsewhere).
_PATH = ":".join(
    [
        str(Path.home() / ".local" / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/Applications/Docker.app/Contents/Resources/bin",
        "/usr/bin",
        "/bin",
        "/usr/sbin",
        "/sbin",
    ]
)

Runner = Callable[[Sequence[str]], int]


def _run(cmd: Sequence[str]) -> int:
    return subprocess.run(list(cmd), check=False, capture_output=True).returncode  # noqa: S603


@dataclass(frozen=True)
class Plan:
    """What the scheduler should look like for this repo."""

    repo: Path
    enabled: bool
    hour: int
    minute: int

    @property
    def label(self) -> str:
        # One agent per repo copy (two people on one Mac get separate schedules).
        digest = hashlib.sha1(str(self.repo.resolve()).encode()).hexdigest()[:8]  # noqa: S324
        return f"com.job-agent.daily.{digest}"

    @property
    def plist_path(self) -> Path:
        return LAUNCH_AGENTS / f"{self.label}.plist"


def parse_time(value: str) -> tuple[int, int]:
    """'08:30' -> (8, 30). Raises ValueError for anything else."""
    parts = value.strip().split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise ValueError(f"SCHEDULE_TIME must be HH:MM (24-hour), got {value!r}")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"SCHEDULE_TIME out of range: {value!r}")
    return hour, minute


def uv_path() -> str:
    return shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")


def plist_bytes(plan: Plan, uv: str) -> bytes:
    """The launchd agent definition (pure: no files touched)."""
    logs = plan.repo / "private" / "logs"
    doc = {
        "Label": plan.label,
        "ProgramArguments": [
            uv,
            "run",
            "--directory",
            str(plan.repo),
            "job-agent",
            "daily",
            "--scheduled",
        ],
        "WorkingDirectory": str(plan.repo),
        "StartCalendarInterval": {"Hour": plan.hour, "Minute": plan.minute},
        "EnvironmentVariables": {"PATH": _PATH},
        "StandardOutPath": str(logs / "daily.log"),
        "StandardErrorPath": str(logs / "daily.log"),
        "RunAtLoad": False,
    }
    return plistlib.dumps(doc)


def status(plan: Plan) -> str:
    installed = plan.plist_path.is_file()
    want = f"on at {plan.hour:02d}:{plan.minute:02d}" if plan.enabled else "off"
    have = "installed" if installed else "not installed"
    return f"schedule: {want} in .env; launchd agent {have} ({plan.plist_path})"


def sync(plan: Plan, runner: Runner = _run, uv: str | None = None) -> str:
    """Make launchd match `.env`. Returns a one-line description of what happened."""
    if sys.platform != "darwin":
        return (
            "schedule: automatic install is macOS-only; on Linux add a cron line like "
            f"'{plan.minute} {plan.hour} * * * cd {plan.repo} && "
            "uv run job-agent daily --scheduled'"
        )
    domain = f"gui/{os.getuid()}"
    path = plan.plist_path
    if not plan.enabled:
        if not path.exists():
            return "schedule: off (nothing installed)"
        runner(["launchctl", "bootout", f"{domain}/{plan.label}"])
        path.unlink()
        return "schedule: turned off (launchd agent removed)"
    content = plist_bytes(plan, uv or uv_path())
    if path.is_file() and path.read_bytes() == content:
        return f"schedule: on at {plan.hour:02d}:{plan.minute:02d} (already installed)"
    (plan.repo / "private" / "logs").mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    runner(["launchctl", "bootout", f"{domain}/{plan.label}"])  # ok if it wasn't loaded
    path.write_bytes(content)
    code = runner(["launchctl", "bootstrap", domain, str(path)])
    if code != 0:
        return f"schedule: wrote {path} but launchctl failed (exit {code}); try `schedule sync`"
    return f"schedule: on — every day at {plan.hour:02d}:{plan.minute:02d} (job-agent daily)"
