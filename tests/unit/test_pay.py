"""Pay parsing (D-027): yearly amount + currency; only with clear pay context."""

import pytest

from job_agent.pipeline.pay import Pay, lpa, parse_pay

L = 100_000  # one lakh


@pytest.mark.parametrize(
    ("text", "lo", "hi", "currency"),
    [
        # INR
        ("Salary: 10-18 LPA", 10 * L, 18 * L, "INR"),
        ("CTC 12 LPA", 12 * L, 12 * L, "INR"),
        ("CTC: 8 - 12 lakhs", 8 * L, 12 * L, "INR"),
        ("12 lakh per annum", 12 * L, 12 * L, "INR"),
        ("₹10L–₹25L a year", 10 * L, 25 * L, "INR"),
        ("Rs. 12,00,000 - 18,00,000 per annum", 12 * L, 18 * L, "INR"),
        ("Pay: ₹15,000.00 - ₹20,000.00 per month", 180_000, 240_000, "INR"),
        ("₹15,000 – ₹20,000 per month", 180_000, 240_000, "INR"),
        ("Stipend 25k/month", 300_000, 300_000, "INR"),
        ("₹50k-80k per month", 600_000, 960_000, "INR"),
        ("INR 6.5 LPA fixed", 6.5 * L, 6.5 * L, "INR"),
        # other currencies
        ("$120k - $150k a year", 120_000, 150_000, "USD"),
        ("Base salary: $135,000 - $160,000", 135_000, 160_000, "USD"),
        ("€60,000 per year", 60_000, 60_000, "EUR"),
        ("Salary: £45k–£55k", 45_000, 55_000, "GBP"),
        ("USD 50/hour", 50 * 2080, 50 * 2080, "USD"),
        ("CA$95,000 annually", 95_000, 95_000, "CAD"),
        ("€4,500 per month", 54_000, 54_000, "EUR"),
        ("S$7k/month", 84_000, 84_000, "SGD"),
    ],
)
def test_parses_pay(text: str, lo: float, hi: float, currency: str) -> None:
    pay = parse_pay(text)
    assert pay is not None
    assert pay.min == pytest.approx(lo)
    assert pay.max == pytest.approx(hi)
    assert pay.currency == currency


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "7L+ learners across personal finance",  # 1% Club: not pay
        "serving 1 lakh customers every day",
        "₹10,000 joining bonus",  # no period
        "managed a monthly budget upwards of ₹50L",  # found in a real posting
        "Founded in 2017, 170,000+ customers",
        "We raised $20M from top investors",  # money, not pay
        "a $5k learning budget",
        "3+ years of experience with Python",
    ],
)
def test_ignores_non_pay_numbers(text: str | None) -> None:
    assert parse_pay(text) is None


def test_labels_and_midpoint() -> None:
    assert Pay(8 * L, 12 * L).mid == 10 * L
    assert Pay(8 * L, 12 * L).label() == "8-12 LPA"
    assert lpa(12).label() == "12 LPA"
    assert Pay(120_000, 150_000, "USD").label() == "$120k-$150k/yr"
    assert Pay(60_000, 60_000, "EUR").label() == "€60k/yr"
    assert Pay(90_000, 90_000, "CHF").label() == "90k CHF/yr"


# --- the rule in the pipeline (D-027) -----------------------------------------------------


def _profile(min_pay: str | None):  # type: ignore[no-untyped-def]
    from pathlib import Path

    from job_agent.profile import load_profile

    base = load_profile(Path(__file__).parents[2] / "config" / "profile.example.yaml")
    targets = base.targets.model_copy(update={"min_pay": min_pay})
    return base.model_copy(update={"targets": targets})


def _job(description: str):  # type: ignore[no-untyped-def]
    from job_agent.models import Job, JobSource

    return Job(
        source=JobSource.MANUAL,
        source_job_id="p-1",
        company="Acme",
        title="Backend Engineer",
        location="Bengaluru",
        url="https://example.com/1",
        description=f"Python, FastAPI. {description}",
    )


def test_low_pay_is_kept_but_ranked_lower() -> None:
    from job_agent.pipeline.filters import evaluate
    from job_agent.pipeline.prescore import LOW_PAY_PENALTY, prescore

    profile = _profile("10 LPA")
    low, fair = _job("Pay: ₹15,000 - ₹20,000 per month"), _job("CTC 8-14 LPA")
    low_result, fair_result = evaluate(low, profile), evaluate(fair, profile)
    assert low_result.passed  # pay never rejects a job
    assert low_result.pay == Pay(180_000, 240_000, "INR")
    assert fair_result.pay == Pay(8 * L, 14 * L, "INR")  # midpoint 11 LPA >= 10: no penalty
    gap = prescore(fair, fair_result, profile) - prescore(low, low_result, profile)
    assert gap == LOW_PAY_PENALTY


def test_rule_compares_only_the_same_currency() -> None:
    from job_agent.pipeline.prescore import pay_below_minimum

    ten_lpa, usd_100k = lpa(10), Pay(100_000, 100_000, "USD")
    assert pay_below_minimum(Pay(6 * L, 12 * L), ten_lpa)  # midpoint 9 LPA
    assert not pay_below_minimum(Pay(8 * L, 12 * L), ten_lpa)  # midpoint 10 is enough
    assert not pay_below_minimum(Pay(50_000, 60_000, "USD"), ten_lpa)  # USD vs INR: not judged
    assert pay_below_minimum(Pay(50_000, 60_000, "USD"), usd_100k)
    assert not pay_below_minimum(None, ten_lpa)
    assert not pay_below_minimum(Pay(1, 2), None)


def test_profile_minimum_in_any_currency_and_old_form() -> None:
    from job_agent.profile import Targets

    base = _profile(None).targets.model_dump()
    assert Targets.model_validate({**base, "min_pay": "10 LPA"}).minimum_pay() == lpa(10)
    usd = Targets.model_validate({**base, "min_pay": "$120k"}).minimum_pay()
    assert usd == Pay(120_000, 120_000, "USD")
    assert Targets.model_validate({**base, "min_pay_lpa": 12}).minimum_pay() == lpa(12)
    assert Targets.model_validate(base).minimum_pay() is None
    with pytest.raises(ValueError, match="not understood"):
        Targets.model_validate({**base, "min_pay": "a lot"})


def test_monid_keeps_googles_salary_chip() -> None:
    from datetime import UTC, datetime

    from job_agent.sources.monid import parse_job

    item = {
        "job_id": "g1", "title": "SDE 1", "company_name": "Acme", "location": "Bengaluru",
        "description": "Build APIs.", "link": "https://g.co/x",
        "attributes": [{"label": "3 days ago"}, {"label": "₹10L–₹25L a year"}],
    }  # fmt: skip
    job = parse_job(item, datetime(2026, 12, 17, tzinfo=UTC))
    assert job is not None
    assert job.description is not None
    assert "Salary: ₹10L–₹25L a year" in job.description
    assert parse_pay(job.description) == Pay(10 * L, 25 * L, "INR")


# --- exchange rates and the pay boost ----------------------------------------------------------

RATES = {"USD": 88.0, "EUR": 100.0}


def test_convert_and_describe_in_your_currency() -> None:
    from job_agent.pipeline.pay import convert, describe

    usd = Pay(60_000, 80_000, "USD")
    assert convert(usd, "INR", RATES) == Pay(5_280_000, 7_040_000, "INR")
    assert convert(usd, "INR", {}) is None  # no rate: not compared
    assert convert(lpa(10), "INR", {}) == lpa(10)  # same currency needs no rate
    assert describe(usd, "INR", RATES) == "$60k-$80k/yr (~52.8-70.4 LPA)"
    assert describe(Pay(90_000, 90_000, "CHF"), "INR", RATES) == "90k CHF/yr"  # no CHF rate


@pytest.mark.parametrize(
    ("pay", "points"),
    [
        (Pay(60_000, 80_000, "USD"), 10),  # ~62 LPA midpoint: >= 2x -> +10
        (Pay(15 * L, 17 * L), 5),  # 16 LPA: >= 1.5x -> +5
        (Pay(10 * L, 12 * L), 0),  # 11 LPA: fine, no bonus
        (Pay(5_000, 7_000, "USD"), -25),  # ~5.3 LPA: below the minimum
        (Pay(90_000, 90_000, "CHF"), 0),  # no rate: not compared
        (None, 0),
    ],
)
def test_pay_points(pay: Pay | None, points: int) -> None:
    from job_agent.pipeline.prescore import pay_points

    assert pay_points(pay, lpa(10), RATES) == points


def test_low_pay_in_another_currency_counts_with_a_rate() -> None:
    from job_agent.pipeline.prescore import pay_below_minimum

    low_usd = Pay(5_000, 7_000, "USD")
    assert pay_below_minimum(low_usd, lpa(10), RATES)
    assert not pay_below_minimum(low_usd, lpa(10), {})  # without a rate it's left alone
