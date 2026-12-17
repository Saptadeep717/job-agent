"""One name per technology (merged spellings) in filters, pre-score families and display."""

from pathlib import Path

from job_agent.models import Job, JobSource
from job_agent.pipeline.filters import evaluate
from job_agent.profile import Profile, load_profile
from job_agent.stacks import canonical_stack, canonical_stacks

EXAMPLE = Path(__file__).parents[2] / "config" / "profile.example.yaml"


def _profile_with_both_spellings(families: bool) -> Profile:
    """Like a real profile that lists both spellings (node.js + nodejs, go + golang)."""
    base = load_profile(EXAMPLE)
    stacks = ["python", "node.js", "nodejs", "typescript", "go", "golang"]
    targets = base.targets.model_copy(update={"target_stacks": stacks})
    fams = {"node": ["node.js", "nodejs"], "go": ["go", "golang"]} if families else {}
    prescore = base.prescore.model_copy(update={"stack_families": fams})
    return base.model_copy(update={"targets": targets, "prescore": prescore})


def test_canonical_names() -> None:
    assert canonical_stack("NodeJS") == "node.js"
    assert canonical_stack("golang") == "go"
    assert canonical_stack("Python") == "python"
    assert canonical_stacks(["node.js", "nodejs", "go", "golang", "python"]) == [
        "go", "node.js", "python",
    ]  # fmt: skip


def test_filters_record_one_tag_per_stack() -> None:
    profile = _profile_with_both_spellings(families=True)
    job = Job(
        source=JobSource.MANUAL,
        source_job_id="s-1",
        company="Acme",
        title="Backend Engineer",
        location="Bengaluru",
        url="https://example.com/1",
        description="We use Node.js (nodejs 20), Golang services and Go tooling, plus Python.",
    )
    assert evaluate(job, profile).stack_tags == ["go", "node.js", "python"]


def test_families_use_merged_names() -> None:
    families = _profile_with_both_spellings(families=True).stack_families()
    assert families["node"] == {"node.js"}
    assert families["go"] == {"go"}


def test_default_families_do_not_count_a_stack_twice() -> None:
    # Without stack_families, each target stack is its own family: spellings must not double up.
    families = _profile_with_both_spellings(families=False).stack_families()
    assert set(families) == {"python", "node.js", "typescript", "go"}
