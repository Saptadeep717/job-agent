import pytest

from job_agent.pipeline.normalise import dedupe_key, normalise_company, normalise_title
from job_agent.profile import Location

LOCS = [Location(name="Bengaluru", aliases=["Bangalore"]), Location(name="Pune")]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Acme Technologies Pvt. Ltd.", "acme"),
        ("ACME India Private Limited", "acme"),
        ("Grafana Labs", "grafana"),
        ("AT&T", "at and t"),
    ],
)
def test_normalise_company(raw: str, expected: str) -> None:
    assert normalise_company(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Software Development Engineer I", "sde 1"),
        ("SDE-1 (Backend)", "sde 1"),
        ("SDE 1", "sde 1"),
        ("Software Engineer II - Platform [REQ-12345]", "software engineer 2 platform"),
    ],
)
def test_normalise_title(raw: str, expected: str) -> None:
    assert normalise_title(raw) == expected


def test_same_job_on_two_sources_gets_same_key() -> None:
    a = dedupe_key("Acme Technologies", "SDE-1 (Backend)", "Bangalore, Karnataka, India", LOCS)
    b = dedupe_key("Acme", "Software Development Engineer I", "Bengaluru", LOCS)
    assert a == b == "acme|sde 1|bengaluru"


def test_different_cities_are_different_jobs() -> None:
    assert dedupe_key("Acme", "SDE 1", "Pune", LOCS) != dedupe_key(
        "Acme", "SDE 1", "Bengaluru", LOCS
    )


# --- aggregator variants (Google Jobs via Monid, D-025) -----------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"), [("Trendlyne.com", "trendlyne"), ("Sarvam.ai", "sarvam")]
)
def test_company_domain_ending_dropped(raw: str, expected: str) -> None:
    assert normalise_company(raw) == expected


@pytest.mark.parametrize(
    ("company", "title"),
    [
        ("Trendlyne.com", "Trendlyne - Backend Engineer - Python"),
        ("Trendlyne", "Backend Engineer - Python - Bangalore"),
        ("Trendlyne", "Hiring for Backend Engineer - Python"),
        ("Trendlyne", "Trendlyne is hiring Backend Engineer - Python"),
    ],
)
def test_aggregator_titles_match_the_official_one(company: str, title: str) -> None:
    official = dedupe_key("Trendlyne", "Backend Engineer - Python", "Bengaluru", LOCS)
    assert dedupe_key(company, title, "Bengaluru, Karnataka", LOCS) == official


def test_company_name_inside_title_is_kept() -> None:
    # Only a leading/trailing company name is noise; "Amazon Pay" is a different team.
    assert dedupe_key("Amazon", "SDE I, Amazon Pay", "Bengaluru", LOCS) != dedupe_key(
        "Amazon", "SDE I", "Bengaluru", LOCS
    )


def test_title_that_is_only_company_and_city_still_has_a_key() -> None:
    assert dedupe_key("Acme", "Acme - Bengaluru", "Bengaluru", LOCS).split("|")[1] != ""
