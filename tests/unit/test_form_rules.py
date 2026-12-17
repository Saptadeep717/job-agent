import pytest

from job_agent.apply.form import match_field, values_from_facts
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
        ("How did you hear about us?", None),
        ("School name", None),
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
