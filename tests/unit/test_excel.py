"""Excel export: sheets, ordering, links, colours and due follow-ups (no database needed)."""

from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from job_agent.tracker.excel import LEVEL_FILLS, STATUS_FILLS, export_xlsx
from job_agent.tracker.report import EXPORT_COLUMNS, ExportRow

TODAY = date(2026, 12, 17)


def _row(job_id: int, **kw: object) -> ExportRow:
    row: ExportRow = dict.fromkeys(EXPORT_COLUMNS)
    row.update(
        job_id=job_id,
        company=f"Co {job_id}",
        title=f"Backend Engineer {job_id}",
        sources="monid",
        job_url=f"https://example.com/jobs/{job_id}",
        date_discovered=TODAY,
        technologies="python",
        status="discovered",
        active=True,
    )
    row.update(kw)
    return row


@pytest.fixture
def workbook(tmp_path: Path):  # type: ignore[no-untyped-def]
    rows = [
        _row(1, prescore=50),
        _row(2, prescore=70, apply_url="https://boards.greenhouse.io/co/jobs/2"),
        _row(3, score=85, match_level="strong", prescore=60),
        _row(4, score=55, match_level="possible"),
        _row(5, score=80, match_level="strong", status="applied",
             application_date=date(2026, 12, 1), follow_up_date=date(2026, 12, 8)),
        _row(6, status="interview", application_date=date(2026, 12, 10)),
        _row(7, prescore=99, active=False),
        _row(8, status="resume_tailored", prepared_on=date(2026, 12, 15), prescore=40),
    ]  # fmt: skip
    path = tmp_path / "tracker.xlsx"
    counts = export_xlsx(rows, path, TODAY, datetime(2026, 12, 17, 9, 0))
    return counts, load_workbook(path)


def _column(ws, header: str) -> list[object]:  # type: ignore[no-untyped-def]
    idx = [c.value for c in ws[1]].index(header) + 1
    return [ws.cell(row=r, column=idx).value for r in range(2, ws.max_row + 1)]


def test_sheets_and_counts(workbook) -> None:  # type: ignore[no-untyped-def]
    counts, wb = workbook
    assert wb.sheetnames == [
        "Summary",
        "By day",
        "Applications",
        "To score",
        "Scored",
        "All",
    ]
    # inactive job 7 only in All; applied/interview never in To score/Scored;
    # Applications = everything started (resume prepared, applied, interview, rejected)
    assert counts == {
        "By day": 4,
        "Applications": 3,
        "To score": 3,
        "Scored": 2,
        "All": 8,
    }


def test_to_score_sorted_by_prescore_with_links(workbook) -> None:  # type: ignore[no-untyped-def]
    _, wb = workbook
    ws = wb["To score"]
    assert _column(ws, "ID") == [2, 1, 8]  # prepared but unscored jobs still need a score
    apply_cell = ws.cell(row=2, column=[c.value for c in ws[1]].index("Apply link") + 1)
    # The URL itself is the text (viewers without link support still show it), and a link.
    assert apply_cell.value == "https://boards.greenhouse.io/co/jobs/2"
    assert apply_cell.hyperlink.target == "https://boards.greenhouse.io/co/jobs/2"
    assert ws.freeze_panes == "C2"
    assert ws.auto_filter.ref == "A1:N4"  # 14 columns incl. Pay and How to apply


def test_scored_sorted_and_coloured_by_level(workbook) -> None:  # type: ignore[no-untyped-def]
    _, wb = workbook
    ws = wb["Scored"]
    assert _column(ws, "ID") == [3, 4]
    level_col = [c.value for c in ws[1]].index("Level") + 1
    assert ws.cell(row=2, column=level_col).fill.fgColor.rgb.endswith(
        LEVEL_FILLS["strong"].fgColor.rgb[-6:]
    )


def test_applications_newest_first_with_dates(workbook) -> None:  # type: ignore[no-untyped-def]
    _, wb = workbook
    ws = wb["Applications"]
    assert _column(ws, "ID") == [8, 6, 5]  # prepared 15 Dec, applied 10 Dec, applied 1 Dec
    assert _column(ws, "Follow up")[2] == "2026-12-08 — DUE"
    assert _column(ws, "Prepared on")[0] == datetime(2026, 12, 15)  # read back as datetime
    status_col = [c.value for c in ws[1]].index("Status") + 1
    assert ws.cell(
        row=3, column=status_col
    ).fill.fgColor.rgb.endswith(  # job 6
        STATUS_FILLS["interview"].fgColor.rgb[-6:]
    )


def test_summary_counts_sources_and_top_jobs(workbook) -> None:  # type: ignore[no-untyped-def]
    _, wb = workbook
    values = [r[:2] for r in wb["Summary"].iter_rows(values_only=True)]
    assert ("Waiting to be scored", 3) in values
    assert ("Follow-ups due", 1) in values
    assert ("monid", 7) in values  # active jobs only
    column_a = [r[0] for r in wb["Summary"].iter_rows(values_only=True)]
    header = column_a.index("Company")  # the top-10 table sits below the counts, not beside them
    assert column_a[header - 1] == "Top 10 to apply (scored, not applied yet)"
    assert column_a[header + 1 : header + 3] == ["Co 3", "Co 4"]  # best score first, not applied
    assert ("Applied (all time)", 2) in values
    assert ("Interviews", 1) in values


def test_applied_rows_turn_green_where_progress_is_shown(workbook) -> None:  # type: ignore[no-untyped-def]
    from job_agent.tracker.excel import ROW_FILLS

    _, wb = workbook
    ws = wb["Applications"]
    ids = _column(ws, "ID")
    company_col = [c.value for c in ws[1]].index("Company") + 1
    row_of = {job_id: i + 2 for i, job_id in enumerate(ids)}
    applied = ws.cell(row=row_of[5], column=company_col).fill.fgColor.rgb
    interview = ws.cell(row=row_of[6], column=company_col).fill.fgColor.rgb
    prepared = ws.cell(row=row_of[8], column=company_col).fill.fgColor.rgb
    assert applied.endswith(ROW_FILLS["applied"].fgColor.rgb[-6:])
    assert interview.endswith(ROW_FILLS["interview"].fgColor.rgb[-6:])
    assert prepared in (None, "00000000")  # prepared, not applied: no colour
    scored_ids = _column(wb["Scored"], "ID")
    assert 5 not in scored_ids  # applied jobs leave the to-do lists


def test_empty_tracker_still_writes_a_valid_workbook(tmp_path: Path) -> None:
    path = tmp_path / "empty.xlsx"
    counts = export_xlsx([], path, TODAY, datetime(2026, 12, 17))
    assert counts == {
        "By day": 0,
        "Applications": 0,
        "To score": 0,
        "Scored": 0,
        "All": 0,
    }
    assert load_workbook(path).sheetnames[0] == "Summary"


def test_activity_by_day_counts_each_kind_on_its_own_date() -> None:
    from job_agent.tracker.excel import activity_by_day

    d17, d18, d19 = date(2026, 12, 17), date(2026, 12, 18), date(2026, 12, 19)
    rows = [
        _row(1, date_discovered=d17),
        _row(2, date_discovered=d17, scored_on=d18, prepared_on=d18, application_date=d19),
        _row(3, date_discovered=d18, scored_on=d18),
    ]
    assert activity_by_day(rows) == [
        (d19, 0, 0, 0, 1),  # newest first
        (d18, 1, 2, 1, 0),
        (d17, 2, 0, 0, 0),
    ]
    assert len(activity_by_day(rows, days=2)) == 2


def test_by_day_sheet_lists_days_counts_and_companies(workbook) -> None:  # type: ignore[no-untyped-def]
    counts, wb = workbook
    ws = wb["By day"]
    assert [c.value for c in ws[1]] == [
        "Date",
        "Found",
        "Scored",
        "Prepared",
        "Applied",
        "Applied to",
    ]
    days = {ws.cell(row=r, column=1).value: r for r in range(2, ws.max_row + 1)}
    dec10 = days[datetime(2026, 12, 10)]
    assert ws.cell(row=dec10, column=5).value == 1
    assert ws.cell(row=dec10, column=6).value == "Co 6 (Backend Engineer 6)"
    total = days["Total (4 days)"]  # 17 Dec (found), 15 Dec (prepared), 10 Dec, 1 Dec (applied)
    assert ws.cell(row=total, column=2).value == 8
    assert ws.cell(row=total, column=5).value == 2
    assert counts["By day"] == 4


def test_workbook_can_open_on_a_chosen_sheet(tmp_path: Path) -> None:
    path = tmp_path / "t.xlsx"
    export_xlsx([], path, TODAY, datetime(2026, 12, 17), open_on="Scored")
    wb = load_workbook(path)
    assert wb.active is not None
    assert wb.active.title == "Scored"
