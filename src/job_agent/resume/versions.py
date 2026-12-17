"""Pick the pre-made resume version for a job and keep its PDF up to date (D-018).

Rule: a trigger keyword in the job title, or at least two distinct triggers in the
description, selects that version (e.g. full-stack); otherwise the default version.
"""

import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path

from job_agent.profile import Profile, ResumeVersion
from job_agent.resume.render import render_resume

Renderer = Callable[[Path, Path, str], Path]
MIN_DESCRIPTION_TRIGGERS = 2


def _hits(keywords: list[str], text: str) -> set[str]:
    low = text.lower()
    return {k for k in keywords if re.search(rf"(?<![\w]){re.escape(k.lower())}(?![\w])", low)}


def pick_version(profile: Profile, title: str, description: str | None) -> ResumeVersion:
    versions = profile.resumes.versions
    default = next(v for v in versions if not v.trigger_keywords)
    for v in versions:
        if not v.trigger_keywords:
            continue
        if _hits(v.trigger_keywords, title):
            return v
        if len(_hits(v.trigger_keywords, description or "")) >= MIN_DESCRIPTION_TRIGGERS:
            return v
    return default


def version_by_name(profile: Profile, name: str) -> ResumeVersion:
    for v in profile.resumes.versions:
        if v.name == name:
            return v
    names = ", ".join(v.name for v in profile.resumes.versions)
    raise ValueError(f"unknown resume version {name!r} (have: {names})")


def version_pdf(
    version: ResumeVersion,
    cache_dir: Path,
    candidate_name: str,
    renderer: Renderer = render_resume,
) -> Path:
    """Cached PDF for a version; re-rendered (and re-checked) when the HTML is newer."""
    pdf = cache_dir / f"{version.name}.pdf"
    if not pdf.exists() or version.path.stat().st_mtime > pdf.stat().st_mtime:
        # Render beside it, then swap in: a new file, so earlier application copies (hard links
        # to the old file) keep exactly the resume that was sent.
        pdf.parent.mkdir(parents=True, exist_ok=True)
        tmp = pdf.with_name(f".{pdf.stem}.rendering.pdf")
        renderer(version.path, tmp, candidate_name)
        os.replace(tmp, pdf)
    return pdf


def link_or_copy(src: Path, dst: Path) -> None:
    """`dst` as a hard link to `src` (no extra disk space), or a copy where links can't be made."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:  # e.g. another disk, or a filesystem without hard links
        shutil.copy2(src, dst)
