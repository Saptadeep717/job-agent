"""Raw landing zone (D-019): every fetched posting as gzipped JSON Lines, plus a rejected.csv.

Layout: private/raw/YYYY-MM-DD/run-<id>.jsonl.gz and run-<id>-rejected.csv.
Files older than the retention window are removed; only paths inside raw_dir are touched.
"""

import csv
import gzip
import logging
import shutil
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

from job_agent.models import Job

log = logging.getLogger(__name__)


def day_dir(raw_dir: Path, day: date) -> Path:
    return raw_dir / day.isoformat()


def write_raw(raw_dir: Path, day: date, run_id: int, jobs: list[Job]) -> Path:
    target = day_dir(raw_dir, day)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"run-{run_id}.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for job in jobs:
            fh.write(job.model_dump_json() + "\n")
    return path


def write_rejected(
    raw_dir: Path, day: date, run_id: int, rows: list[tuple[Job, list[str]]]
) -> Path:
    target = day_dir(raw_dir, day)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"run-{run_id}-rejected.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["company", "title", "location", "source", "reasons", "url"])
        for job, reasons in rows:
            writer.writerow(
                [
                    job.company,
                    job.title,
                    job.location or "",
                    job.source.value,
                    "; ".join(reasons),
                    job.url,
                ]
            )
    return path


def read_raw(raw_dir: Path, since: date) -> Iterator[Job]:
    """All postings from snapshots dated on/after `since` (for `refilter`)."""
    if not raw_dir.is_dir():
        return
    for folder in sorted(p for p in raw_dir.iterdir() if p.is_dir()):
        try:
            if date.fromisoformat(folder.name) < since:
                continue
        except ValueError:
            continue
        for path in sorted(folder.glob("run-*.jsonl.gz")):
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        yield Job.model_validate_json(line)


def prune(raw_dir: Path, today: date, keep_days: int) -> list[Path]:
    """Delete dated snapshot folders older than keep_days. Returns what was removed."""
    removed: list[Path] = []
    if not raw_dir.is_dir():
        return removed
    cutoff = today - timedelta(days=keep_days)
    root = raw_dir.resolve()
    for folder in raw_dir.iterdir():
        try:
            folder_day = date.fromisoformat(folder.name)
        except ValueError:
            continue  # never touch anything that isn't a dated snapshot folder
        if folder.is_dir() and folder_day < cutoff and folder.resolve().parent == root:
            shutil.rmtree(folder)
            removed.append(folder)
            log.info("raw_snapshot_pruned", extra={"folder": folder.name})
    return removed
