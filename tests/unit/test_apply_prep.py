import os
from datetime import date
from pathlib import Path

import pytest

from job_agent.apply.channel import application_channel, how_to_apply
from job_agent.facts import Facts
from job_agent.profile import load_profile
from job_agent.resume.versions import pick_version, version_by_name, version_pdf

PROFILE = load_profile(Path(__file__).parents[2] / "config" / "profile.example.yaml")
# example versions: fullstack (triggers: full stack, fullstack, react, next.js), main (default)


@pytest.mark.parametrize(
    ("title", "desc", "expected"),
    [
        ("Full Stack Engineer", "", "fullstack"),
        ("Backend Engineer", "We use React and Next.js on the frontend", "fullstack"),
        ("Backend Engineer", "Nice to have: some React", "main"),  # one mention isn't enough
        ("AI Engineer", "Python, LLMs, RAG", "main"),
        ("Backend Engineer", None, "main"),
    ],
)
def test_pick_version(title: str, desc: str | None, expected: str) -> None:
    assert pick_version(PROFILE, title, desc).name == expected


def test_version_by_name_rejects_unknown() -> None:
    assert version_by_name(PROFILE, "main").name == "main"
    with pytest.raises(ValueError, match="unknown resume version"):
        version_by_name(PROFILE, "golang")


def test_version_pdf_renders_once_and_rerenders_when_html_changes(tmp_path: Path) -> None:
    html = tmp_path / "main.html"
    html.write_text("<h1>x</h1>")
    version = version_by_name(PROFILE, "main").model_copy(update={"path": html})
    calls: list[Path] = []

    def fake_render(src: Path, out: Path, name: str) -> Path:
        calls.append(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"%PDF fake")
        return out

    pdf = version_pdf(version, tmp_path / "cache", "Jane Doe", fake_render)
    version_pdf(version, tmp_path / "cache", "Jane Doe", fake_render)
    assert len(calls) == 1  # cached
    future = pdf.stat().st_mtime + 10
    os.utime(html, (future, future))
    version_pdf(version, tmp_path / "cache", "Jane Doe", fake_render)
    assert len(calls) == 2  # HTML newer -> re-rendered (and re-checked)


@pytest.mark.parametrize(
    ("link", "contains"),
    [
        ("https://job-boards.greenhouse.io/acme/jobs/1", "Greenhouse"),
        ("https://jobs.lever.co/acme/x/apply", "Lever"),
        ("https://jobs.ashbyhq.com/acme/x/application", "Ashby"),
        ("https://www.linkedin.com/jobs/view/1", "never automated"),
        ("https://www.naukri.com/job-listings-x", "Naukri"),
        ("https://careers.example.com/1", "careers site"),
        # Regression: Google Jobs (Monid) links to job sites were called "company careers site"
        ("https://wellfound.com/jobs/4846251-software-engineer", "Wellfound job site"),
        ("https://cutshort.io/job/SDE-1-UI-Bengaluru", "Cutshort job site"),
        ("https://www.instahyre.com/job-447960-backend", "Instahyre job site"),
        ("https://bebee.com/in/jobs/sde-i-data-engineer", "BeBee job site"),
    ],
)
def test_application_channel(link: str, contains: str) -> None:
    assert contains in application_channel(link)


def test_facts_compute_experience_and_mark_missing() -> None:
    facts = Facts(full_name="Jane", career_start="2025-07", current_ctc="10 LPA")
    assert facts.total_experience(date(2026, 12, 17)) == "1 year 5 months (since 2025-07)"
    assert facts.total_experience(date(2025, 7, 20)) == "0 months (since 2025-07)"
    answers = dict(facts.answers(date(2026, 12, 17)))
    assert answers["Full name"] == "Jane"
    assert answers["Notice period"] == "ASK"
    assert answers["Current CTC"] == "10 LPA"
    assert "Notice period" in facts.missing()


def test_hidden_ctc_is_never_shown() -> None:
    facts = Facts(current_ctc="10 LPA", share_current_ctc=False)
    assert dict(facts.answers())["Current CTC"] == "prefer not to disclose"


def test_application_resume_is_a_hard_link_that_keeps_what_was_sent(tmp_path: Path) -> None:
    # Named copies share disk space with the version PDF, and editing the resume later does
    # not change the file already sent to a company.
    from job_agent.profile import ResumeVersion
    from job_agent.resume.versions import link_or_copy, version_pdf

    html = tmp_path / "main.html"
    html.write_text("<h1>v1</h1>")
    renders = iter([b"%PDF-v1", b"%PDF-v2"])

    def fake_render(_src: Path, out: Path, _name: str) -> Path:
        out.write_bytes(next(renders))
        return out

    version = ResumeVersion(name="main", path=html)
    base = version_pdf(version, tmp_path / "versions", "Jane Doe", fake_render)
    sent = tmp_path / "applications" / "Jane_Doe_SDE1_Acme.pdf"
    link_or_copy(base, sent)
    assert sent.stat().st_ino == base.stat().st_ino  # same bytes on disk, no copy
    assert sent.read_bytes() == b"%PDF-v1"

    import os

    os.utime(html, (base.stat().st_mtime + 10, base.stat().st_mtime + 10))  # resume edited
    base = version_pdf(version, tmp_path / "versions", "Jane Doe", fake_render)
    assert base.read_bytes() == b"%PDF-v2"
    assert sent.read_bytes() == b"%PDF-v1"  # what Acme received is unchanged


def test_link_or_copy_replaces_an_existing_file(tmp_path: Path) -> None:
    from job_agent.resume.versions import link_or_copy

    src, dst = tmp_path / "a.pdf", tmp_path / "out" / "b.pdf"
    src.write_bytes(b"new")
    dst.parent.mkdir()
    dst.write_bytes(b"old")
    link_or_copy(src, dst)
    assert dst.read_bytes() == b"new"


@pytest.mark.parametrize(
    ("link", "label"),
    [
        ("https://job-boards.greenhouse.io/acme/jobs/1", "Form (Greenhouse) - fill works"),
        ("https://jobs.ashbyhq.com/acme/x", "Form (Ashby) - fill works"),
        ("https://www.linkedin.com/jobs/view/1", "LinkedIn - manual"),
        ("https://www.naukri.com/job-listings-x", "Naukri - manual"),
        ("https://in.indeed.com/viewjob?jk=1", "Indeed - via company site"),
        ("https://wellfound.com/jobs/1", "Wellfound - manual"),
        ("https://careers.example.com/1", "Company site - manual"),
        (None, ""),
    ],
)
def test_how_to_apply(link: str | None, label: str) -> None:
    assert how_to_apply(link) == label
