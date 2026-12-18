from pathlib import Path

import pytest
import yaml

from job_agent.apply.answers import (
    Question,
    heard_about,
    label_key,
    load_answers,
    questions_path,
    save_questions,
)
from job_agent.facts import Facts
from job_agent.models import JobSource


@pytest.mark.parametrize(
    ("sightings", "expected"),
    [
        ([(JobSource.GREENHOUSE, "https://boards.greenhouse.io/acme/jobs/1")], "Company website"),
        ([(JobSource.GMAIL_ALERT, "https://www.linkedin.com/jobs/view/1")], "LinkedIn"),
        ([(JobSource.GMAIL_ALERT, "https://www.naukri.com/job-listings-x")], "Naukri"),
        ([(JobSource.MONID, "https://www.linkedin.com/jobs/view/2")], "LinkedIn"),
        ([(JobSource.MONID, "https://cutshort.io/job/x")], "Job board"),
        # earliest sighting decides
        ([(JobSource.LINKEDIN, "https://in.linkedin.com/jobs/view/3"),
          (JobSource.LEVER, "https://jobs.lever.co/acme/x")], "LinkedIn"),
        ([(JobSource.MANUAL, "https://careers.example.com/1")], None),  # unknown -> ask
    ],
)  # fmt: skip
def test_heard_about(sightings: list[tuple[JobSource, str]], expected: str | None) -> None:
    assert heard_about(sightings) == expected


def test_worked_at_uses_past_employers() -> None:
    facts = Facts(worked_here_before="No", past_employers=["Example Tech Labs"])
    assert facts.worked_at("Example") == "Yes"
    assert facts.worked_at("Example Tech Labs Pvt. Ltd.") == "Yes"
    assert facts.worked_at("Acme") == "No"
    tata = Facts(past_employers=["Tata Motors"])
    assert tata.worked_at("Tata Consultancy Services") is None  # not the same company; unknown


def test_label_key_ignores_case_space_and_required_marks() -> None:
    assert label_key("  Why Acme?  *") == label_key("why acme?✱") == "why acme?"


def test_questions_round_trip_and_answers_load(tmp_path: Path) -> None:
    qfile = questions_path(tmp_path, 7)
    n = save_questions(
        qfile, 7, "Acme", "Backend Engineer", "https://x",
        [Question("Why Acme? *", "textarea", True), Question("Shift?", "select", False, ["A"])],
    )  # fmt: skip
    assert n == 2
    doc = yaml.safe_load(qfile.read_text())
    assert doc["questions"][0] == {"label": "Why Acme? *", "kind": "textarea", "required": True}
    assert doc["questions"][1]["options"] == ["A"]

    afile = qfile.with_name("answers.yaml")
    afile.write_text(yaml.safe_dump({"answers": {"Why Acme?": "Because...", "Shift?": ""}}))
    assert load_answers(afile) == {"why acme?": "Because..."}  # empty answers ignored
    assert load_answers(tmp_path / "missing.yaml") == {}
    afile.write_text("answers: [1, 2]")
    with pytest.raises(ValueError, match="mapping"):
        load_answers(afile)
