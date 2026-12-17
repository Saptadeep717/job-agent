"""Render a resume HTML file to a one-page PDF and verify it parses cleanly (D-010).

The PDF is written only if every check passes:
  - exactly one page
  - the first extracted line is the candidate's name (parsers often take line 1 as the name)
  - the contact line keeps visible " | " separators and exactly one email is found
  - no "·" separators and no "(cid:N)" garbage from unmapped glyphs
Uses the locally installed Google Chrome (headless); temp files live in a TemporaryDirectory.
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path

from pdfminer.high_level import extract_text
from pypdf import PdfReader, PdfWriter

DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


class ResumeCheckError(Exception):
    """The rendered PDF failed one or more checks; nothing was written."""


def chrome_path() -> str:
    """CHROME_PATH from the shell or .env, else the standard macOS location."""
    from job_agent.config import get_settings

    return os.environ.get("CHROME_PATH") or get_settings().chrome_path or DEFAULT_CHROME


def _print_pdf(html: Path, pdf: Path, chrome: str) -> None:
    # Local tool: runs the user's own Chrome binary with a fixed argument list (no shell).
    subprocess.run(  # noqa: S603
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf}",
            html.resolve().as_uri(),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )


def check_pdf(pdf: Path, name: str) -> list[str]:
    problems: list[str] = []
    pages = len(PdfReader(pdf).pages)
    if pages != 1:
        problems.append(f"expected 1 page, got {pages}")
    text = extract_text(pdf)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or lines[0] != name:
        problems.append(f"first line is {lines[0] if lines else ''!r}, expected the name {name!r}")
    contact = next((line for line in lines[:4] if "@" in line), "")
    if "|" not in contact:
        problems.append(f"contact line lost its separators: {contact!r}")
    emails = EMAIL_RE.findall(text)
    if len(emails) != 1:
        problems.append(f"expected exactly one email, found {emails}")
    if "·" in text:
        problems.append("found '·' separator; use commas")
    if "(cid:" in text:
        problems.append("found (cid:N) garbage; a glyph did not map to text")
    return problems


def render_resume(html: Path, output: Path, name: str, chrome: str | None = None) -> Path:
    """Render + check; write `output` only if all checks pass, else raise ResumeCheckError."""
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.pdf"
        _print_pdf(html, raw, chrome or chrome_path())
        problems = check_pdf(raw, name)
        if problems:
            raise ResumeCheckError(f"{html.name}: " + "; ".join(problems))
        writer = PdfWriter(clone_from=PdfReader(raw))
        writer.add_metadata({"/Author": name, "/Title": f"{name} - Resume"})
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("wb") as fh:
            writer.write(fh)
    return output
