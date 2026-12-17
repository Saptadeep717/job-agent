from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from job_agent.models import Job, JobSource
from job_agent.pipeline.filters import FilterResult, evaluate, parse_experience
from job_agent.pipeline.prescore import prescore
from job_agent.profile import load_profile

PROFILE = load_profile(Path(__file__).parents[2] / "config" / "profile.example.yaml")
# example profile: Bengaluru, max 3 yrs, stacks python/node.js/typescript/go, skip java/.net/php,
# exclude senior/sr/lead/principal/manager/director/intern, priority: Example Corp


def _job(
    title: str, desc: str = "", location: str | None = "Bengaluru, India", **kw: object
) -> Job:
    data: dict[str, object] = {
        "source": JobSource.GREENHOUSE,
        "source_job_id": "1",
        "company": "Acme",
        "title": title,
        "location": location,
        "url": "https://example.com/j/1",
        "description": desc,
    }
    data.update(kw)
    return Job.model_validate(data)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2-4 years of experience", (2, 4)),
        ("3+ years building APIs; 5+ years preferred", (3, None)),
        ("1 to 3 yrs", (1, 3)),
        ("Freshers welcome", (0, None)),
        ("Founded 25 years ago? 0\u20131 year exp", (0, 1)),
        ("No numbers here", (None, None)),
    ],
)
def test_parse_experience(text: str, expected: tuple[int | None, int | None]) -> None:
    assert parse_experience(text) == expected


def test_good_backend_job_passes_with_tags() -> None:
    r = evaluate(_job("Software Engineer - Backend", "Python, FastAPI, 1-3 years"), PROFILE)
    assert r.passed
    assert r.stack_tags == ["python"]
    assert (r.experience_min, r.experience_max) == (1, 3)


@pytest.mark.parametrize(
    ("job", "reason"),
    [
        (_job("Senior Software Engineer", "Python"), "title excluded: senior"),
        (_job("Sr. Backend Engineer", "Python"), "title excluded: sr"),
        (_job("Account Executive", "Sales"), "title not a target role"),
        (_job("Software Engineer", "Python, 5+ years"), "needs 5+ years (max 3)"),
        (_job("Java Developer", "Spring"), "non-target stack in title: java"),
        (_job("Software Engineer", "Java, Spring Boot"), "non-target stack only: java"),
        (_job("Software Engineer", "Python", location="Austin, TX"), "location not targeted"),
    ],
)
def test_rejections_explain_why(job: Job, reason: str) -> None:
    r = evaluate(job, PROFILE)
    assert not r.passed
    assert any(x.startswith(reason) for x in r.reasons), r.reasons


def test_exclusions_ignore_the_matched_role_phrase() -> None:
    from job_agent.profile import Profile

    data = PROFILE.model_dump()
    data["targets"]["title_keywords"] = [
        *data["targets"]["title_keywords"],
        "member of technical staff",
    ]
    data["targets"]["exclude_title_words"] = [*data["targets"]["exclude_title_words"], "staff"]
    prof = Profile.model_validate(data)
    assert evaluate(_job("Member of Technical Staff", "Python"), prof).passed
    assert not evaluate(_job("Senior Member of Technical Staff", "Python"), prof).passed
    assert not evaluate(_job("Staff Software Engineer", "Python"), prof).passed


def test_javascript_is_not_java_and_go_needs_context() -> None:
    r = evaluate(_job("Software Engineer", "JavaScript and Node.js; we go fast"), PROFILE)
    assert r.passed
    assert r.stack_tags == ["node.js"]  # "go fast" is not Go
    r2 = evaluate(_job("Software Engineer", "Services in Go, Postgres"), PROFILE)
    assert "go" in r2.stack_tags


def test_remote_india_and_jobspy_remote_allowed() -> None:
    assert evaluate(_job("Backend Engineer", "Python", location="Remote - India"), PROFILE).passed
    linkedin_remote = _job(
        "Backend Engineer", "Python", location="Remote", source=JobSource.LINKEDIN
    )
    assert evaluate(linkedin_remote, PROFILE).passed
    assert not evaluate(_job("Backend Engineer", "Python", location="Remote"), PROFILE).passed


@pytest.mark.parametrize(
    ("company", "agency"),
    [
        ("SP Staffing", True),
        ("Seacross Recruitment Services", True),
        ("Orcapod Consulting Services", True),
        ("Capsource Talent Services", True),
        ("Glean", False),
        ("Razorpay", False),
    ],
)
def test_staffing_agencies_detected(company: str, agency: bool) -> None:
    from job_agent.pipeline.prescore import is_staffing_agency

    assert is_staffing_agency(company) is agency


def test_staffing_agency_ranks_below_same_job_at_real_employer() -> None:
    now = datetime(2026, 12, 18, tzinfo=UTC)
    real = _job("Backend Engineer", "Python", company="Acme", posted_at=now)
    agency = _job("Backend Engineer", "Python", company="SP Staffing", posted_at=now)
    r = evaluate(real, PROFILE)
    assert prescore(agency, r, PROFILE, now=now) == prescore(real, r, PROFILE, now=now) - 25


@pytest.mark.parametrize(
    ("tags", "others", "points"),
    [
        (["python", "go", "node.js"], ["java"], 22),  # 3 of 4 families = 75% of 30
        (["python"], [], 30),
        ([], ["java"], 0),
        ([], [], 12),  # nothing mentioned: neutral
        (["node.js", "nodejs", "typescript"], [], 30),  # one family, counted once
    ],
)
def test_stack_coverage_points(tags: list[str], others: list[str], points: int) -> None:
    from job_agent.pipeline.prescore import _stack_points

    families = {
        "python": {"python", "django", "fastapi"},
        "node": {"node.js", "nodejs", "express", "typescript"},
        "go": {"go", "golang"},
    }
    assert _stack_points(tags, others, families) == points


def test_prescore_ranks_priority_fresh_matching_jobs_higher() -> None:
    now = datetime(2026, 12, 18, tzinfo=UTC)
    strong = _job(
        "SDE 1 - Backend", "Python, Node.js, TypeScript", company="Example Corp", posted_at=now
    )
    weak = _job("Software Engineer", "", posted_at=now - timedelta(days=20))
    s_strong = prescore(strong, evaluate(strong, PROFILE), PROFILE, now=now)
    s_weak = prescore(weak, FilterResult(passed=True), PROFILE, now=now)
    assert 0 <= s_weak < s_strong <= 100
    assert s_strong >= 80


def test_data_scientist_profile_ranks_ds_roles() -> None:
    from job_agent.pipeline.prescore import _stack_points

    ds = load_profile(Path(__file__).parents[2] / "config" / "profile.example.data-scientist.yaml")
    job = _job("Data Scientist", "Python, pandas, PyTorch and SQL; 1-3 years")
    r = evaluate(job, ds)
    assert r.passed
    assert set(r.stack_tags) >= {"python", "pandas", "pytorch", "sql"}
    # families: python, deep_learning, data -> 3 of 3 found, no non-target stacks -> 30
    assert _stack_points(r.stack_tags, r.other_stacks, ds.stack_families()) == 30
    now = datetime(2026, 12, 18, tzinfo=UTC)
    strong = prescore(job.model_copy(update={"posted_at": now}), r, ds, now=now)
    generic = prescore(
        _job("Analytics Associate", "SQL", posted_at=now), FilterResult(passed=True), ds, now=now
    )
    assert strong > generic
    assert evaluate(_job("Backend Engineer", "Java"), ds).passed is False


def test_default_families_when_profile_has_none() -> None:
    from job_agent.profile import Profile

    data = PROFILE.model_dump()
    data["prescore"] = {}
    prof = Profile.model_validate(data)
    assert prof.stack_families() == {s: {s} for s in prof.targets.target_stacks}


def test_fast_stack_check_matches_the_full_patterns() -> None:
    # The substring pre-check must never change a result (verified on 12.9k real postings).
    from job_agent.pipeline.filters import _has, _word

    texts = [
        "We use C# and .NET Core", "ASP.NET MVC", "Node.js / NodeJS services", "node backend",
        "Written in Go, with gRPC", "golang microservices", "go fast and ship",
        "Java (not JavaScript)", "JavaScript only", "Kotlin + Swift mobile", "",
    ]  # fmt: skip
    terms = ["c#", ".net", "node.js", "nodejs", "go", "golang", "java", "javascript", "kotlin"]
    for text in texts:
        for term in terms:
            assert _has(term, text, text.lower()) == (_word(term).search(text) is not None), (
                term,
                text,
            )


# --- remote roles open worldwide (allow_remote_worldwide) -----------------------------------


def _worldwide_profile(on: bool):  # type: ignore[no-untyped-def]
    targets = PROFILE.targets.model_copy(update={"allow_remote_worldwide": on})
    return PROFILE.model_copy(update={"targets": targets})


@pytest.mark.parametrize(
    ("location", "description", "kept"),
    [
        ("Remote, Global", "Build our auth service.", True),  # Supabase-style
        ("Remote, APAC", "Build our auth service.", True),
        ("Remote", "We hire globally - work from anywhere.", True),
        ("Remote", "Build our auth service.", False),  # bare Remote: usually US-only
        ("Remote - US", "Work from anywhere in the US.", False),  # names a country
        ("Remote, United States", "Global team.", False),
        ("Remote, Global", "Applicants must be based in the US.", False),  # restricted
        ("Remote, Global", "You must be authorized to work in the United States.", False),
        ("Remote, Global", "Open to US-only candidates.", False),
    ],
)
def test_worldwide_remote(location: str, description: str, kept: bool) -> None:
    from job_agent.pipeline.filters import _location_ok

    job = _job("Backend Engineer", desc=description, location=location)
    assert _location_ok(job, _worldwide_profile(True))[0] is kept
    assert _location_ok(job, _worldwide_profile(False))[0] is False  # off by default
