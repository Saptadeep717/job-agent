import pytest

from job_agent.apply.form import EEO_LABEL, choose_option, match_field, values_from_facts
from job_agent.facts import Facts


@pytest.mark.parametrize(
    ("label", "key"),
    [
        ("First Name *", "first_name"),
        ("Last name", "last_name"),
        ("Full name✱", "full_name"),
        ("Name", "full_name"),
        ("Current Company Name", "current_company"),  # not the candidate's name
        ("Email address", "email"),
        ("Mobile number", "phone"),
        ("LinkedIn Profile", "linkedin_url"),
        ("GitHub URL", "github_url"),
        ("Portfolio / Website", "portfolio_url"),
        ("Notice period (in days)", "notice_period"),
        ("Expected CTC (LPA)", "expected_ctc"),
        ("Total years of experience", "years"),
        ("How did you hear about us?", "heard_from"),
        ("Where did you find this job?", "heard_from"),
        ("Have you ever worked for Acme before?", "worked_here"),
        ("Have you previously been employed by Acme?", "worked_here"),
        ("Are you willing to relocate to Bengaluru?", "willing_to_relocate"),
        ("School name", "school"),
        ("Name of your university", "school"),  # not the candidate's name
        ("Degree", "degree"),
        ("Discipline", "field_of_study"),
        ("CGPA", "gpa"),
        ("Year of graduation", "graduation_year"),
        ("Why do you want to work here?", None),  # company question -> answers.yaml
    ],
)
def test_match_field(label: str, key: str | None) -> None:
    assert match_field(label) == key


def test_values_only_from_provided_facts_and_ctc_needs_consent() -> None:
    facts = Facts(
        full_name="Jane Q Doe", email="j@x.com", current_ctc="10 LPA", career_start="2025-07"
    )
    values = values_from_facts(facts)
    assert values["first_name"] == "Jane"
    assert values["last_name"] == "Q Doe"
    assert "current_ctc" not in values  # share_current_ctc not set -> never filled
    assert "notice_period" not in values  # unknown -> left for the user
    assert (
        values_from_facts(facts.model_copy(update={"share_current_ctc": True}))["current_ctc"]
        == "10 LPA"
    )


@pytest.mark.parametrize(
    ("options", "candidates", "expected"),
    [
        (["Select...", "LinkedIn", "Referral"], ["LinkedIn"], 1),
        (["Job board", "LinkedIn Job Post"], ["LinkedIn"], 1),  # all answer words in option
        (["Bachelor's Degree", "Master's Degree"], ["Bachelor of Engineering"], 0),
        (["Yes", "No"], ["Yes, within India"], 0),
        (["Referral", "Careers Page", "Other"], ["Company website", "careers page"], 1),  # alias
        (["Electronics Engineering", "Telecommunications Engineering"],
         ["Electronics & Telecommunication Engineering"], None),  # tie -> unclear -> the user
        (["Referral", "Other"], ["LinkedIn"], None),  # nothing fits -> never a guess
        (["--", "Select one"], ["No"], None),  # placeholders are never picked
    ],
)  # fmt: skip
def test_choose_option(options: list[str], candidates: list[str], expected: int | None) -> None:
    assert choose_option(options, candidates) == expected


@pytest.mark.parametrize(
    "label", ["Gender", "Race/Ethnicity", "Veteran status", "Disability status", "Pronouns"]
)
def test_eeo_questions_are_never_filled(label: str) -> None:
    assert EEO_LABEL.search(label)
    assert not EEO_LABEL.search("Notice period")


def test_values_include_education_and_per_job_answers() -> None:
    facts = Facts(school="Example University", graduation_year=2024, worked_here_before="No")
    values = values_from_facts(facts, extra={"heard_from": "LinkedIn", "worked_here": "Yes"})
    assert values["school"] == "Example University"
    assert values["graduation_year"] == "2024"
    assert values["heard_from"] == "LinkedIn"
    assert values["worked_here"] == "Yes"  # per-job answer overrides the usual one
