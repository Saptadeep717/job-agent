import csv
from datetime import date
from pathlib import Path

from job_agent.models import Job, JobSource
from job_agent.pipeline.rawstore import prune, read_raw, write_raw, write_rejected


def _job(i: int) -> Job:
    return Job(
        source=JobSource.LEVER,
        source_job_id=str(i),
        company="Acme",
        title=f"Engineer {i}",
        location="Pune, India",
        url=f"https://jobs.lever.co/acme/{i}",
        description='Line one, with "quotes"\nLine two',
    )


def test_raw_roundtrip_and_rejected_csv(tmp_path: Path) -> None:
    day = date(2026, 12, 18)
    path = write_raw(tmp_path, day, 7, [_job(1), _job(2)])
    assert path.name == "run-7.jsonl.gz"
    assert [j.source_job_id for j in read_raw(tmp_path, since=day)] == ["1", "2"]
    assert list(read_raw(tmp_path, since=date(2026, 12, 19))) == []

    csv_path = write_rejected(tmp_path, day, 7, [(_job(3), ["title not a target role", "x"])])
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert rows[0]["reasons"] == "title not a target role; x"


def test_prune_only_removes_old_dated_folders(tmp_path: Path) -> None:
    (tmp_path / "2026-10-01").mkdir()
    (tmp_path / "2026-12-17").mkdir()
    (tmp_path / "notes").mkdir()  # not a dated folder: must never be touched
    removed = prune(tmp_path, today=date(2026, 12, 18), keep_days=30)
    assert [p.name for p in removed] == ["2026-10-01"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2026-12-17", "notes"]
