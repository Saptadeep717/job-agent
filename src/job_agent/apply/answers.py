"""Per-job question and answer files for application forms (D-034).

`fill` saves the questions it could not answer from facts to `questions.yaml`. Claude drafts
answers from the job description and the resume, the user approves them, and they are saved to
`answers.yaml`; the next `fill` pastes them in. Everything lives in one stable folder per job:

    private/output/applications/job-<id>/questions.yaml | answers.yaml | cover_letter.txt
"""

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

from job_agent.models import JobSource


@dataclass
class Question:
    label: str
    kind: str  # text, textarea, select, radio, combobox, yes/no, checkbox...
    required: bool
    options: list[str] = field(default_factory=list)


def job_dir(output_dir: Path, job_id: int) -> Path:
    return output_dir / "applications" / f"job-{job_id}"


def questions_path(output_dir: Path, job_id: int) -> Path:
    return job_dir(output_dir, job_id) / "questions.yaml"


def answers_path(output_dir: Path, job_id: int) -> Path:
    return job_dir(output_dir, job_id) / "answers.yaml"


def cover_letter_path(output_dir: Path, job_id: int) -> Path:
    return job_dir(output_dir, job_id) / "cover_letter.txt"


def label_key(label: str) -> str:
    """Compare labels loosely: case, spacing and required markers (*, ✱) don't matter."""
    return re.sub(r"\s+", " ", re.sub(r"[*✱]", " ", label)).strip().lower()


def save_questions(
    path: Path, job_id: int, company: str, title: str, link: str, questions: Iterable[Question]
) -> int:
    items = [asdict(q) for q in questions]
    for item in items:
        if not item["options"]:
            del item["options"]
    doc = {
        "job_id": job_id,
        "company": company,
        "title": title,
        "link": link,
        "saved_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "questions": items,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return len(items)


def load_answers(path: Path) -> dict[str, str]:
    """Approved answers keyed by `label_key(question)`. Empty answers are ignored."""
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw = data.get("answers") or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: 'answers' must be a mapping of question -> answer")
    return {label_key(str(q)): str(a).strip() for q, a in raw.items() if str(a or "").strip()}


# "How did you hear about this job?" — from where the job was actually found (honest, per job).
_SITE_NAMES = {"linkedin.com": "LinkedIn", "naukri.com": "Naukri", "indeed.": "Indeed"}
_BOARD_SOURCES = {JobSource.GREENHOUSE, JobSource.LEVER, JobSource.ASHBY}


def heard_about(sightings: Iterable[tuple[JobSource, str]]) -> str | None:
    """Earliest sighting first. Company boards -> 'Company website'; job sites by name."""
    for source, url in sightings:
        if source in _BOARD_SOURCES:
            return "Company website"
        host = urlparse(url).netloc.lower()
        for part, name in _SITE_NAMES.items():
            if part in host:
                return name
        if source in (JobSource.MONID, JobSource.WELLFOUND, JobSource.YC):
            return "Job board"
    return None
