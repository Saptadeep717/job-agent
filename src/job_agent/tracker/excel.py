"""The tracker as a formatted Excel workbook (opens in Excel, Numbers, Google Sheets, VS Code).

Sheets: Summary · By day · Applications · To score · Scored · All. Every table has a frozen
bold header, filters, sensible widths, links (full URL as text, so every viewer can show and
copy it; clickable where the viewer supports links) and colour for scores, statuses and due
follow-ups.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from job_agent.tracker.report import EXPORT_COLUMNS, ExportRow

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(bold=True, color="FFFFFF")
LINK_FONT = Font(color="1F5FBF", underline="single")
MUTED_FONT = Font(color="8A8A8A")
TITLE_FONT = Font(bold=True, size=14)
SECTION_FONT = Font(bold=True, size=11, color="1F3A5F")

LEVEL_FILLS = {
    "strong": PatternFill("solid", fgColor="B7E1B0"),
    "good": PatternFill("solid", fgColor="DDF0D3"),
    "possible": PatternFill("solid", fgColor="FFF2B3"),
    "low": PatternFill("solid", fgColor="E6E6E6"),
}
STATUS_FILLS = {
    "applied": PatternFill("solid", fgColor="C6EFCE"),
    "interview": PatternFill("solid", fgColor="8FD19E"),
    "rejected": PatternFill("solid", fgColor="F8D0D0"),
    "resume_tailored": PatternFill("solid", fgColor="FFF2B3"),
}
# Whole-row colours where progress is shown (Applications, All): applied light green,
# interview darker green, rejected light red. To-do sheets (To score, Scored) never list these.
ROW_FILLS = {
    "applied": PatternFill("solid", fgColor="E2F5E6"),
    "interview": PatternFill("solid", fgColor="C6EFCE"),
    "rejected": PatternFill("solid", fgColor="FBE3E3"),
}
DUE_FONT = Font(bold=True, color="C00000")
SUBMITTED = {"applied", "interview", "rejected"}
# Any job you have started on: resume prepared, form filled, submitted, or an outcome.
IN_APPLICATIONS = {"resume_tailored", "form_completed", "awaiting_approval", *SUBMITTED}


@dataclass(frozen=True)
class Col:
    """One output column: header, source key in ExportRow, width, and how to render it."""

    header: str
    key: str
    width: int
    kind: str = "text"  # text | int | date | link | level | status | followup


TO_SCORE = [
    Col("ID", "job_id", 7, "int"),
    Col("Pre-score", "prescore", 10, "int"),
    Col("Company", "company", 24),
    Col("Role", "title", 44),
    Col("Location", "location", 22),
    Col("Found on", "sources", 16),
    Col("Posted", "date_posted", 11, "date"),
    Col("Found", "date_discovered", 11, "date"),
    Col("Min yrs", "experience_min", 8, "int"),
    Col("Pay", "pay", 14),
    Col("Stacks", "technologies", 18),
    Col("How to apply", "how_to_apply", 26),
    Col("Job link", "job_url", 40, "link"),
    Col("Apply link", "apply_url", 40, "link"),
]
SCORED = [
    Col("ID", "job_id", 7, "int"),
    Col("Score", "score", 8, "int"),
    Col("Level", "match_level", 10, "level"),
    Col("Company", "company", 24),
    Col("Role", "title", 44),
    Col("Location", "location", 20),
    Col("Found on", "sources", 16),
    Col("Pay", "pay", 14),
    Col("Gaps", "gaps", 30),
    Col("Blockers", "blockers", 24),
    Col("Status", "status", 15, "status"),
    Col("How to apply", "how_to_apply", 26),
    Col("Job link", "job_url", 40, "link"),
    Col("Apply link", "apply_url", 40, "link"),
]
APPLICATIONS = [
    Col("ID", "job_id", 7, "int"),
    Col("Company", "company", 24),
    Col("Role", "title", 40),
    Col("Status", "status", 16, "status"),
    Col("Prepared on", "prepared_on", 12, "date"),
    Col("Applied on", "application_date", 12, "date"),
    Col("Follow up", "follow_up_date", 16, "followup"),
    Col("Last update", "last_update", 12, "date"),
    Col("Posting closed", "posting_closed_on", 14, "date"),
    Col("Confirmation", "confirmation_id", 16),
    Col("Score", "score", 8, "int"),
    Col("Level", "match_level", 10, "level"),
    Col("Resume", "resume_version", 11),
    Col("Resume file", "resume_path", 40),
    Col("Notes", "notes", 30),
    Col("Apply link", "apply_url", 40, "link"),
    Col("Job link", "job_url", 40, "link"),
]
_ALL_WIDTHS = {
    "title": 40, "company": 22, "location": 20, "gaps": 28, "blockers": 22, "notes": 28,
    "job_url": 40, "apply_url": 40, "resume_path": 40, "how_to_apply": 26,
}  # fmt: skip
_ALL_KINDS = {
    "job_url": "link", "apply_url": "link", "match_level": "level", "status": "status",
    "follow_up_date": "followup", "date_posted": "date", "date_discovered": "date",
    "application_date": "date", "prepared_on": "date", "last_update": "date", "scored_on": "date",
    "posting_closed_on": "date",
}  # fmt: skip
ALL = [
    Col(c.replace("_", " ").capitalize(), c, _ALL_WIDTHS.get(c, 13), _ALL_KINDS.get(c, "text"))
    for c in EXPORT_COLUMNS
]


def _write_cell(ws: Worksheet, r: int, c: int, col: Col, row: ExportRow, today: date) -> None:
    value = row.get(col.key)
    cell = ws.cell(row=r, column=c)
    if col.kind == "link":
        if isinstance(value, str) and value.startswith("http"):
            cell.value = value  # the URL itself: viewers without link support still show it
            cell.hyperlink = value
            cell.font = LINK_FONT
        return
    if isinstance(value, bool):
        value = "yes" if value else "no"
    cell.value = value  # type: ignore[assignment]
    if col.kind in ("date", "followup") and isinstance(value, date):
        cell.number_format = "yyyy-mm-dd"
    if col.kind == "level" and isinstance(value, str) and value in LEVEL_FILLS:
        cell.fill = LEVEL_FILLS[value]
    if col.key == "score" and isinstance(row.get("match_level"), str):
        cell.fill = LEVEL_FILLS.get(str(row["match_level"]), PatternFill())
    if col.kind == "status" and isinstance(value, str) and value in STATUS_FILLS:
        cell.fill = STATUS_FILLS[value]
    if (
        col.kind == "followup"
        and isinstance(value, date)
        and row.get("status") == "applied"
        and value <= today
    ):
        cell.font = DUE_FONT
        cell.value = f"{value.isoformat()} — DUE"


def _table(
    ws: Worksheet,
    cols: Sequence[Col],
    rows: Sequence[ExportRow],
    today: date,
    start: int = 1,
    first_col: int = 1,
    color_rows: bool = False,
) -> None:
    """A formatted table at (`start`, `first_col`): header, rows, filter, freeze, widths."""
    for c, col in enumerate(cols, start=first_col):
        cell = ws.cell(row=start, column=c, value=col.header)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(c)].width = col.width
    for r, row in enumerate(rows, start=start + 1):
        for c, col in enumerate(cols, start=first_col):
            _write_cell(ws, r, c, col, row, today)
        if row.get("active") is False:
            for c in range(first_col, first_col + len(cols)):
                ws.cell(row=r, column=c).font = MUTED_FONT
        row_fill = ROW_FILLS.get(str(row.get("status"))) if color_rows else None
        if row_fill:
            for c in range(first_col, first_col + len(cols)):
                target = ws.cell(row=r, column=c)
                if target.fill.fgColor.rgb in (None, "00000000"):  # keep score/status colours
                    target.fill = row_fill
    first, last = get_column_letter(first_col), get_column_letter(first_col + len(cols) - 1)
    ws.auto_filter.ref = f"{first}{start}:{last}{start + max(len(rows), 1)}"
    ws.freeze_panes = f"C{start + 1}"  # header row and the first two columns stay visible
    ws.row_dimensions[start].height = 20


def _sorted(rows: list[ExportRow], key: Callable[[ExportRow], tuple[int, int]]) -> list[ExportRow]:
    return sorted(rows, key=key)


def _num(v: object) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else -1


TOP_COLUMNS = [  # Summary's top-10 table: Company first, so column A suits labels and names
    Col("Company", "company", 26),
    Col("Role", "title", 44),
    Col("Score", "score", 8, "int"),
    Col("Level", "match_level", 10, "level"),
    Col("Location", "location", 22),
    Col("Apply link", "apply_url", 40, "link"),
    Col("Job link", "job_url", 40, "link"),
]


def _count_block(ws: Worksheet, line: int, title: str, counts: list[tuple[str, int]]) -> int:
    """A titled 'label | count' list in columns A-B; returns the next free row."""
    ws.cell(row=line, column=1, value=title).font = SECTION_FONT
    line += 1
    if not counts:
        ws.cell(row=line, column=1, value="none yet").font = MUTED_FONT
        return line + 2
    for name, n in counts:
        label = ws.cell(row=line, column=1, value=name.replace("_", " "))
        fill = LEVEL_FILLS.get(name) or STATUS_FILLS.get(name)
        if fill:
            label.fill = fill
        value = ws.cell(row=line, column=2, value=n)
        value.alignment = Alignment(horizontal="left")
        line += 1
    return line + 1


def _summary(
    ws: Worksheet,
    rows: list[ExportRow],
    today: date,
    generated: datetime,
) -> None:
    """One vertical layout (nothing side by side), so it lines up in Numbers, Excel, Sheets."""
    ws["A1"] = "job-agent tracker"
    ws["A1"].font = TITLE_FONT
    ws["A2"] = f"Generated {generated:%Y-%m-%d %H:%M} · {len(rows)} jobs"
    ws["A2"].font = MUTED_FONT

    active = [r for r in rows if r["active"]]
    week_ago = today.toordinal() - 6
    applied_dates = [r["application_date"] for r in rows if isinstance(r["application_date"], date)]
    due = sum(
        1
        for r in rows
        if r["status"] == "applied"
        and isinstance(r["follow_up_date"], date)
        and r["follow_up_date"] <= today
    )
    unscored = [r for r in active if r["score"] is None and r["status"] not in SUBMITTED]
    glance = [
        ("Waiting to be scored", len(unscored)),
        ("Scored", sum(1 for r in active if r["score"] is not None)),
        ("Applied (all time)", len(applied_dates)),
        ("Applied in the last 7 days", sum(1 for d in applied_dates if d.toordinal() >= week_ago)),
        ("Interviews", sum(1 for r in rows if r["status"] == "interview")),
        ("Follow-ups due", due),
    ]  # fmt: skip
    line = _count_block(ws, 4, "At a glance", glance)
    if due:
        for r in range(5, 5 + len(glance)):
            if ws.cell(row=r, column=1).value == "Follow-ups due":
                ws.cell(row=r, column=2).font = DUE_FONT
    sources = Counter(s.strip() for r in active for s in str(r["sources"]).split(",") if s.strip())
    levels = Counter(str(r["match_level"]) for r in active if r["match_level"])
    statuses = Counter(str(r["status"]) for r in rows if r["status"] in IN_APPLICATIONS)
    line = _count_block(ws, line, "Jobs by source", sources.most_common())
    order = ["strong", "good", "possible", "low"]
    line = _count_block(
        ws, line, "Scored jobs by level", [(k, levels[k]) for k in order if levels[k]]
    )
    line = _count_block(ws, line, "Applications by status", statuses.most_common())

    top = _sorted(
        [r for r in active if r["score"] is not None and r["status"] not in SUBMITTED],
        key=lambda r: (-_num(r["score"]), _num(r["job_id"])),
    )[:10]
    ws.cell(
        row=line, column=1, value="Top 10 to apply (scored, not applied yet)"
    ).font = SECTION_FONT
    if top:
        _table(ws, TOP_COLUMNS, top, today, start=line + 1)
    else:
        ws.cell(row=line + 1, column=1, value="nothing scored yet: run /hunt").font = MUTED_FONT
    for c, col in enumerate(TOP_COLUMNS, start=1):  # widths fit both the counts and the table
        ws.column_dimensions[get_column_letter(c)].width = col.width
    ws.freeze_panes = None


ACTIVITY_DAYS = 60
ACTIVITY_COLUMNS = [
    ("Date", 16), ("Found", 8), ("Scored", 8), ("Prepared", 10), ("Applied", 9),
    ("Applied to", 70),
]  # fmt: skip
DayCounts = tuple[date, int, int, int, int]  # date, found, scored, prepared, applied


def activity_by_day(rows: list[ExportRow], days: int = ACTIVITY_DAYS) -> list[DayCounts]:
    """Counts per day with any activity, newest first (at most `days` days).

    Found = jobs first saved that day; Scored = latest score given that day; Prepared = resume
    prepared (`apply`) that day; Applied = submissions recorded that day.
    """
    keys = ("date_discovered", "scored_on", "prepared_on", "application_date")
    counts: dict[date, list[int]] = {}
    for row in rows:
        for i, key in enumerate(keys):
            d = row.get(key)
            if isinstance(d, date):
                counts.setdefault(d, [0, 0, 0, 0])[i] += 1
    out: list[DayCounts] = []
    for d in sorted(counts, reverse=True)[:days]:
        found, scored, prepared, applied = counts[d]
        out.append((d, found, scored, prepared, applied))
    return out


def _applied_to(rows: list[ExportRow]) -> dict[date, str]:
    """Day -> "Company (role), …" for submissions recorded that day."""
    names: dict[date, list[str]] = {}
    for row in sorted(rows, key=lambda r: _num(r["job_id"])):
        d = row.get("application_date")
        if isinstance(d, date):
            names.setdefault(d, []).append(f"{row['company']} ({row['title']})")
    return {d: ", ".join(v) for d, v in names.items()}


def _activity_sheet(ws: Worksheet, rows: list[ExportRow]) -> int:
    """'By day': one row per day with activity, newest first, totals at the bottom."""
    for c, (header, width) in enumerate(ACTIVITY_COLUMNS, start=1):
        cell = ws.cell(row=1, column=c, value=header)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.freeze_panes = "B2"
    data = activity_by_day(rows)
    if not data:
        ws.cell(row=2, column=1, value="no activity yet").font = MUTED_FONT
        return 0
    applied_to = _applied_to(rows)
    for r, (day, *numbers) in enumerate(data, start=2):
        ws.cell(row=r, column=1, value=day).number_format = "ddd dd mmm yyyy"
        for i, n in enumerate(numbers, start=2):
            ws.cell(row=r, column=i, value=n or None)  # zero shown as blank
        if numbers[3]:  # a day you applied: highlight it
            ws.cell(row=r, column=5).fill = STATUS_FILLS["applied"]
        ws.cell(row=r, column=6, value=applied_to.get(day))
    total = 2 + len(data)
    totals = [
        sum(found for _, found, _, _, _ in data),
        sum(scored for _, _, scored, _, _ in data),
        sum(prepared for _, _, _, prepared, _ in data),
        sum(applied for _, _, _, _, applied in data),
    ]
    ws.cell(
        row=total, column=1, value=f"Total ({len(data)} day{'s' if len(data) != 1 else ''})"
    ).font = Font(bold=True)
    for i, n in enumerate(totals, start=2):
        ws.cell(row=total, column=i, value=n).font = Font(bold=True)
    return len(data)


def export_xlsx(
    rows: list[ExportRow],
    path: Path,
    today: date,
    generated: datetime,
    open_on: str | None = None,
) -> dict[str, int]:
    """Write the workbook; returns rows per sheet. `open_on` = the sheet shown when opened."""
    wb = Workbook()
    summary = wb.active
    if summary is None:  # pragma: no cover - a new Workbook always has one sheet
        summary = wb.create_sheet()
    summary.title = "Summary"
    _summary(summary, rows, today, generated)

    active = [r for r in rows if r["active"]]
    to_score = _sorted(
        [r for r in active if r["score"] is None and r["status"] not in SUBMITTED],
        key=lambda r: (-_num(r["prescore"]), _num(r["job_id"])),
    )
    scored = _sorted(
        [r for r in active if r["score"] is not None and r["status"] not in SUBMITTED],
        key=lambda r: (-_num(r["score"]), _num(r["job_id"])),
    )
    applications = sorted(  # most recent activity first
        [r for r in rows if r["status"] in IN_APPLICATIONS],
        key=lambda r: str(r["application_date"] or r["prepared_on"] or ""),
        reverse=True,
    )
    sheets = {"Applications": (APPLICATIONS, applications), "To score": (TO_SCORE, to_score),
              "Scored": (SCORED, scored), "All": (ALL, rows)}  # fmt: skip
    by_day = _activity_sheet(wb.create_sheet("By day"), rows)
    for name, (cols, data) in sheets.items():
        progress = name in ("Applications", "All")  # where applied rows turn green
        _table(wb.create_sheet(name), cols, data, today, color_rows=progress)
    path.parent.mkdir(parents=True, exist_ok=True)
    if open_on and open_on in wb.sheetnames:
        wb.active = wb.sheetnames.index(open_on)
        for ws in wb.worksheets:  # only one sheet may be "selected" or Excel shows a group
            ws.sheet_view.tabSelected = ws.title == open_on
    wb.save(path)
    return {"By day": by_day} | {name: len(data) for name, (_, data) in sheets.items()}
