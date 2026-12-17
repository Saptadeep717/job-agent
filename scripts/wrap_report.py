"""Debug helper: render a resume and list wrapped lines that are mostly empty (short tails)."""

import itertools
import sys
import tempfile
from pathlib import Path

from pdfminer.high_level import extract_text
from pypdf import PdfReader

from job_agent.resume.render import _print_pdf as render
from job_agent.resume.render import chrome_path

html = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    pdf = Path(tmp) / "x.pdf"
    render(html, pdf, chrome_path())
    print("pages:", len(PdfReader(pdf).pages))
    lines = [ln for ln in extract_text(pdf).splitlines() if ln.strip()]
    for prev, ln in itertools.pairwise(lines):
        if len(ln) < 45 and not ln.isupper() and prev[:1] != "" and len(prev) > 90:
            print(f"short tail ({len(ln):>2} chars): {ln!r}  <- after: ...{prev[-40:]!r}")
