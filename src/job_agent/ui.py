"""Terminal tables (rich) for the listing commands. Machine output (`--json`) never goes here."""

from collections.abc import Sequence
from datetime import date

from rich.console import Console
from rich.table import Table
from rich.text import Text

console = Console(highlight=False)

LEVEL_STYLE = {"strong": "bold green", "good": "green", "possible": "yellow", "low": "dim"}
STATUS_STYLE = {
    "interview": "bold green",
    "applied": "cyan",
    "resume_tailored": "yellow",
    "evaluated": "white",
    "rejected": "red",
    "discovered": "dim",
}


def score_text(score: int | None, level: str | None = None) -> Text:
    if score is None:
        return Text("-", style="dim")
    return Text(str(score), style=LEVEL_STYLE.get(level or "", ""))


def prescore_text(prescore: int | None) -> Text:
    if prescore is None:
        return Text("-", style="dim")
    style = "bold green" if prescore >= 70 else "green" if prescore >= 60 else ""
    return Text(str(prescore), style=style)


def status_text(status: str) -> Text:
    return Text(status.replace("_", " "), style=STATUS_STYLE.get(status, ""))


def link_text(url: str | None, label: str) -> Text:
    """A clickable link in terminals that support it (iTerm2, VS Code, Terminal on recent macOS)."""
    if not url:
        return Text("-", style="dim")
    return Text(label, style=f"link {url} underline blue")


def jobs_table(title: str, caption: str | None = None) -> Table:
    table = Table(title=title, caption=caption, title_justify="left", header_style="bold")
    table.add_column("ID", justify="right", style="dim", no_wrap=True)  # the job ID to act on
    return table


def print_table(table: Table) -> None:
    console.print(table)


def key_values(title: str, rows: Sequence[tuple[str, str | Text]]) -> None:
    table = Table(title=title, title_justify="left", show_header=False, box=None, padding=(0, 1))
    table.add_column(style="bold", no_wrap=True)
    table.add_column()
    for k, v in rows:
        table.add_row(k, v)
    console.print(table)


def follow_up_text(follow_up: date | None, status: str, today: date) -> Text:
    if follow_up is None or status != "applied":
        return Text("")
    if follow_up <= today:
        return Text("FOLLOW UP", style="bold red")
    return Text(follow_up.isoformat(), style="dim")
