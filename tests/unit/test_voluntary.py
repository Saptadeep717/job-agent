from pathlib import Path

import pytest

from job_agent.apply.voluntary import DECLINE_OPTIONS, Voluntary, load_voluntary


def test_off_unless_enabled() -> None:
    assert Voluntary(gender="Male").answer_for("Gender") == []  # enabled defaults to false


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Gender", ["Male"]),
        ("Sex*", ["Male"]),
        ("What are your pronouns?", ["he/him"]),
        ("Are you Hispanic/Latino?", ["No"]),
        ("Veteran Status", ["I am not a protected veteran"]),
        ("Sexual orientation", None),  # not set -> default (decline + its other wordings)
        ("I consent to the demographic survey", []),  # no category: never answered
    ],
)
def test_categories_and_default(question: str, expected: list[str] | None) -> None:
    v = Voluntary(
        enabled=True, gender="Male", pronouns="he/him", hispanic_latino="No",
        veteran_status="I am not a protected veteran", default="Prefer not to say",
    )  # fmt: skip
    got = v.answer_for(question)
    if expected is None:
        assert got[0] == "Prefer not to say"
        assert set(DECLINE_OPTIONS) <= set(got)
    else:
        assert got == expected


def test_sexual_orientation_is_not_read_as_gender() -> None:
    v = Voluntary(enabled=True, gender="Male")
    assert v.answer_for("Sexual orientation") == []


def test_load(tmp_path: Path) -> None:
    assert load_voluntary(tmp_path / "missing.yaml") == Voluntary()
    f = tmp_path / "v.yaml"
    f.write_text("enabled: true\ngender: Female\n")
    assert load_voluntary(f).answer_for("Gender") == ["Female"]
    f.write_text("enabled: true\nshoe_size: 9\n")
    with pytest.raises(ValueError, match="shoe_size"):
        load_voluntary(f)
