"""Render a resume HTML file to a one-page PDF and verify it parses cleanly.

Usage:
    uv run python scripts/render_resume.py INPUT.html OUTPUT.pdf --name "Full Name"

Thin wrapper over job_agent.resume.render (the same code `job-agent apply` uses).
"""

import argparse
import sys
from pathlib import Path

from job_agent.resume.render import ResumeCheckError, render_resume


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("html", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--name", required=True, help="candidate name; also set as PDF author")
    args = parser.parse_args()
    try:
        render_resume(args.html, args.output, args.name)
    except ResumeCheckError as exc:
        print(f"FAILED {exc}")
        return 1
    print(f"OK {args.html.name} -> {args.output} (1 page, name first, contact separators, 1 email)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
