from pathlib import Path

import pytest

from job_agent.profile import Candidate, load_profile

EXAMPLE = Path(__file__).parents[2] / "config" / "profile.example.yaml"


def test_example_profile_is_valid() -> None:
    profile = load_profile(EXAMPLE)
    assert profile.triage.score_top_n == 20
    assert profile.targets.title_keywords == [
        "software engineer",
        "software developer",
        "sde",
        "backend",
        "full stack",
    ]


@pytest.mark.parametrize(
    ("company", "expected"),
    [
        ("Razorpay", "Jane_Doe_SDE1_Razorpay.pdf"),
        ("goldman sachs", "Jane_Doe_SDE1_GoldmanSachs.pdf"),
        ("Zeta (Better World Technology)", "Jane_Doe_SDE1_ZetaBetterWorldTechnology.pdf"),
        ("!!!", "Jane_Doe_SDE1_Company.pdf"),
        ("OpenAI", "Jane_Doe_SDE1_OpenAI.pdf"),
        ("MongoDB", "Jane_Doe_SDE1_MongoDB.pdf"),
        ("Observe.AI", "Jane_Doe_SDE1_ObserveAI.pdf"),
    ],
)
def test_resume_filename_is_sanitised(company: str, expected: str) -> None:
    assert Candidate(first_name="Jane", last_name="Doe").resume_filename(company) == expected


def _write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "profile.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_missing_file_has_helpful_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match=r"profile\.example\.yaml"):
        load_profile(tmp_path / "nope.yaml")


def test_unknown_keys_are_rejected(tmp_path: Path) -> None:
    text = EXAMPLE.read_text(encoding="utf-8") + "\nunexpected_key: 1\n"
    with pytest.raises(ValueError, match="invalid profile"):
        load_profile(_write(tmp_path, text))


def test_two_default_resume_versions_rejected(tmp_path: Path) -> None:
    text = EXAMPLE.read_text(encoding="utf-8").replace(
        "      trigger_keywords: [full stack, fullstack, react, next.js]\n", ""
    )
    with pytest.raises(ValueError, match="exactly one resume version"):
        load_profile(_write(tmp_path, text))


def test_thresholds_must_be_ordered(tmp_path: Path) -> None:
    text = EXAMPLE.read_text(encoding="utf-8").replace("good_min: 65", "good_min: 90")
    with pytest.raises(ValueError, match="strong_min > good_min"):
        load_profile(_write(tmp_path, text))


def test_data_scientist_example_is_valid() -> None:
    ds = load_profile(EXAMPLE.with_name("profile.example.data-scientist.yaml"))
    assert ds.candidate.resume_filename("Acme") == "Jane_Doe_DS_Acme.pdf"
    assert "applied ml / data science" in {k.lower() for k in ds.triage.role_fit}
    assert ds.stack_families()["deep_learning"] == {"pytorch", "tensorflow"}


def test_role_fit_values_are_bounded(tmp_path: Path) -> None:
    text = EXAMPLE.read_text(encoding="utf-8").replace(
        "backend / AI-backend: 20", "backend / AI-backend: 25"
    )
    with pytest.raises(ValueError, match="role_fit"):
        load_profile(_write(tmp_path, text))
