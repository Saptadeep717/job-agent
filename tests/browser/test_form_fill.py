"""Fill local fake ATS forms in headless Chrome and prove nothing is ever submitted.

Run with: uv run pytest -m browser   (needs Google Chrome installed)
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Page, sync_playwright

from job_agent.apply.form import fill_form
from job_agent.apply.voluntary import Voluntary
from job_agent.facts import Facts

pytestmark = pytest.mark.browser
FORMS = Path(__file__).parents[1] / "fixtures" / "forms"
FACTS = Facts(
    full_name="Jane Doe",
    email="jane@example.com",
    phone="+91-0000000000",
    current_company="Example Corp",
    github_url="https://github.com/example",
    linkedin_url="https://linkedin.com/in/example",
)


@pytest.fixture
def page() -> Iterator[Page]:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        yield browser.new_page()
        browser.close()


@pytest.fixture
def resume(tmp_path: Path) -> Path:
    p = tmp_path / "Jane_Doe_SDE1_Acme.pdf"
    p.write_bytes(b"%PDF-1.4 fake")
    return p


def test_greenhouse_like_form(page: Page, resume: Path) -> None:
    page.goto((FORMS / "greenhouse_like.html").as_uri())
    report = fill_form(page, FACTS, resume, cover_letter=None)

    assert page.input_value("#first_name") == "Jane"
    assert page.input_value("#last_name") == "Doe"
    assert page.input_value("#email") == "jane@example.com"
    assert page.input_value("#company") == "Example Corp"
    assert page.input_value("#li") == "prefilled-by-user"  # never overwritten
    assert page.input_value("#notice") == ""  # unknown fact -> left for the user
    assert page.eval_on_selector("#resume", "el => el.files[0].name") == resume.name
    assert any("Notice period" in n for n in report.needs_you)
    assert any("sponsorship" in n for n in report.needs_you)  # select left for the user
    assert page.evaluate("window.__submitted") is False


def test_lever_like_form_with_cover_letter(page: Page, resume: Path) -> None:
    page.goto((FORMS / "lever_like.html").as_uri())
    fill_form(page, FACTS, resume, cover_letter="Dear team, ...")
    assert page.input_value("input[name=name]") == "Jane Doe"
    assert page.input_value("input[name=email]") == "jane@example.com"
    assert page.input_value("input[name=org]") == "Example Corp"
    assert page.input_value("input[name='urls[GitHub]']") == "https://github.com/example"
    assert page.input_value("textarea[name=comments]") == "Dear team, ..."
    assert page.evaluate("window.__submitted") is False


def test_rich_form_dropdowns_radios_yes_no_and_questions(page: Page, resume: Path) -> None:
    page.goto((FORMS / "rich_form.html").as_uri())
    facts = FACTS.model_copy(
        update={"school": "Example University", "degree": "Bachelor of Engineering",
                "willing_to_relocate": "Yes"}
    )  # fmt: skip
    report = fill_form(
        page, facts, resume,
        extra={"heard_from": "Company website", "worked_here": "No"},
        answers={"preferred shift": "Day"},
    )  # fmt: skip

    assert page.input_value("#school") == "Example University"  # typed, then picked from list
    assert page.input_value("#degree") == "Bachelor's Degree"
    assert page.input_value("#hear") == "Careers Page"  # via the "careers page" alias
    assert page.is_checked("input[name=worked][value=n]")
    assert page.evaluate("window.__pressed") == "rel-yes"
    assert page.input_value("#shift") == "Day"  # approved answer from answers.yaml
    assert page.input_value("#gender") == ""  # voluntary: never filled
    assert "Gender" in report.voluntary
    assert not page.is_checked("#consent")  # consent is always the user's
    asked = {q.label: q for q in report.questions}
    assert "Why do you want to work at Acme? *" in asked  # saved for Claude to draft
    assert asked["Why do you want to work at Acme? *"].required
    assert "I agree to the privacy policy" in asked
    assert page.evaluate("window.__submitted") is False


def test_unclear_dropdown_is_left_and_saved_with_its_options(page: Page, resume: Path) -> None:
    page.goto((FORMS / "rich_form.html").as_uri())
    report = fill_form(page, FACTS, resume, extra={"heard_from": "Naukri"})
    assert page.input_value("#hear") == ""  # no Naukri / job board option -> not guessed
    hear = next(q for q in report.questions if q.label.startswith("How did you hear"))
    assert hear.options == ["Referral", "Careers Page", "LinkedIn"]
    assert any("How did you hear" in n for n in report.needs_you)


def test_voluntary_answers_only_when_opted_in(page: Page, resume: Path) -> None:
    page.goto((FORMS / "rich_form.html").as_uri())
    report = fill_form(page, FACTS, resume, voluntary=Voluntary(enabled=True, gender="Female"))
    assert page.input_value("#gender") == "Female"
    assert "Gender" not in report.voluntary
    assert all(q.label != "Gender" for q in report.questions)  # never saved for Claude
    assert not page.is_checked("#consent")  # consent stays manual even when opted in
