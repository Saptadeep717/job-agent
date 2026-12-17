"""Read the stated pay range from a job posting: yearly amount + currency. No LLM (D-027).

INR (needs pay context, so "7L+ learners", "1 lakh customers", "a budget of ₹50L" or a
"₹10,000 joining bonus" are not pay):
    "10-18 LPA", "CTC: 8 - 12 lakhs", "₹10L–₹25L a year", "Rs. 12,00,000 - 18,00,000 per annum",
    "₹15,000 – ₹20,000 per month", "25k/month"
Other currencies (USD, EUR, GBP, CAD, AUD, SGD, AED, CHF; by symbol or code):
    "$120k - $150k a year", "€60,000 per year", "£45k–£55k", "USD 50/hour", "CA$95,000 annually"
    A period (year/month/hour/week) is needed, or a pay word just before ("Salary: £45k").

Amounts are converted to per-year in their own currency; the minimum-pay rule compares only
the same currency (no exchange rates, which would go stale).
"""

import re
from dataclasses import dataclass

_NUM = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_SEP = r"\s*(?:-|–|—|to)\s*"
_PAY_WORDS = re.compile(
    r"\b(?:ctc|salary|pay|package|compensation|stipend|remuneration|base|ote|wage)\b", re.I
)
_YEARLY = r"(?:per\s*(?:annum|year)|p\.?\s*a\b\.?|/\s*(?:yr|year|annum)|a\s+year|annually)"
HOURS_PER_YEAR = 2080

# ---- INR ---------------------------------------------------------------------------------------
_CUR_INR = r"(?:₹|rs\.?|inr)"
# Lakh amounts. Groups: cur1, lo, cur2, hi, unit, yearly
_LAKH = re.compile(
    rf"({_CUR_INR}\s*)?({_NUM})\s*(?:l|lakhs?|lacs?)?(?:{_SEP}({_CUR_INR}\s*)?({_NUM}))?\s*"
    rf"(lpa|lakhs?|lacs?|l)\b(\s*{_YEARLY})?",
    re.I,
)
# Rupee amounts with a period. Groups: lo, k1, hi, k2, period
_RUPEES = re.compile(
    rf"{_CUR_INR}\s*({_NUM})\s*(k)?(?:{_SEP}(?:{_CUR_INR}\s*)?({_NUM})\s*(k)?)?\s*"
    r"(?:/\s*|per\s+|a\s+|an\s+)?(month|mo|annum|year|yr|pm|pa)\b",
    re.I,
)
# "25k/month" with no currency sign (Indian job sites; not "S$7k/month"). Groups: lo, hi
_K_MONTH = re.compile(
    rf"(?<![$€£\w.,])({_NUM})\s*k(?:{_SEP}({_NUM})\s*k)?\s*(?:/|per)\s*month\b", re.I
)

# ---- other currencies --------------------------------------------------------------------------
_CODES = ("USD", "EUR", "GBP", "CAD", "AUD", "SGD", "AED", "CHF")
_PREFIX_SYMBOLS = {
    "CA$": "CAD", "C$": "CAD", "AU$": "AUD", "A$": "AUD", "S$": "SGD",
    "$": "USD", "€": "EUR", "£": "GBP",
}  # fmt: skip
_SYMBOL = "|".join(re.escape(s) for s in sorted(_PREFIX_SYMBOLS, key=len, reverse=True))
_CODE = "|".join(_CODES)
# Groups: sym, code, lo, k1, sym2, code2, hi, k2, period, annually
_FOREIGN = re.compile(
    rf"(?:({_SYMBOL})|\b({_CODE})\s*)({_NUM})\s*([km])?"
    rf"(?:{_SEP}(?:({_SYMBOL})|({_CODE})\s*)?({_NUM})\s*([km])?)?"
    r"(?:\s*(?:/|per|a|an)\s*(year|yr|annum|month|mo|hour|hr|week|wk)\b|\s*(annually))?",
    re.I,
)
_PERIOD_FACTOR = {
    "year": 1, "yr": 1, "annum": 1, "annually": 1, "month": 12, "mo": 12,
    "hour": HOURS_PER_YEAR, "hr": HOURS_PER_YEAR, "week": 52, "wk": 52,
}  # fmt: skip
_SYMBOL_OF = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "CA$", "AUD": "A$", "SGD": "S$"}

# Cheap pre-check (plain substrings; ~20x faster than regexes on long postings). Tokens must not
# hide inside common words ("rs." is in "years.", "lac" in "lack").
_HINTS = (
    "₹", "lpa", "lakh", " lacs", " lac ", " inr", "inr ", " rs.", " rs ", "(rs", "per annum",
    "per month", "/month", "k/month", " ctc", "ctc:", "salary", "$", "€", "£", "usd", "eur",
    "gbp", "cad ", "aud", "sgd", "aed", "chf", "per hour", "/hour", "/hr", "per year", "/year",
)  # fmt: skip


@dataclass(frozen=True)
class Pay:
    """A yearly pay range in one currency (amounts in whole currency units)."""

    min: float
    max: float
    currency: str = "INR"

    @property
    def mid(self) -> float:
        return (self.min + self.max) / 2

    def label(self) -> str:
        if self.currency == "INR":
            lo, hi = round(self.min / 100_000, 1), round(self.max / 100_000, 1)
            return f"{lo:g} LPA" if lo == hi else f"{lo:g}-{hi:g} LPA"
        sym = _SYMBOL_OF.get(self.currency)

        def money(v: float) -> str:
            text = f"{round(v / 1000):g}k" if v >= 1000 else f"{round(v):g}"
            return f"{sym}{text}" if sym else f"{text} {self.currency}"

        lo_s, hi_s = money(self.min), money(self.max)
        return f"{lo_s}/yr" if lo_s == hi_s else f"{lo_s}-{hi_s}/yr"


def lpa(value: float) -> Pay:
    """An INR amount given in LPA (lakh per year), e.g. the older `min_pay_lpa: 10`."""
    return Pay(value * 100_000, value * 100_000, "INR")


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def _make(lo: float, hi: float, currency: str, floor: float, ceiling: float) -> Pay | None:
    """Discard misreads outside a plausible yearly range for the currency."""
    lo, hi = sorted((lo, hi))
    if lo < floor or hi > ceiling:
        return None
    return Pay(round(lo, 2), round(hi, 2), currency)


def _inr(lo_lpa: float, hi_lpa: float) -> Pay | None:
    return _make(lo_lpa * 100_000, hi_lpa * 100_000, "INR", 50_000, 50_000_000)


def _lakh_has_context(m: re.Match[str], text: str) -> bool:
    # "LPA" or a yearly period is enough; a bare ₹/lakh needs a pay word just before it.
    if m.group(5).lower() == "lpa" or m.group(6):
        return True
    return bool(_PAY_WORDS.search(text[max(0, m.start() - 40) : m.start()]))


def _parse_inr(text: str) -> Pay | None:
    for m in _LAKH.finditer(text):
        if _lakh_has_context(m, text):
            lo = _num(m.group(2))
            return _inr(lo, _num(m.group(4)) if m.group(4) else lo)
    r = _RUPEES.search(text)
    if r:
        lo = _num(r.group(1)) * (1000 if r.group(2) else 1)
        hi = _num(r.group(3)) * (1000 if r.group(4) else 1) if r.group(3) else lo
        yearly = 12 if r.group(5).lower() in ("month", "mo", "pm") else 1
        return _inr(lo * yearly / 100_000, hi * yearly / 100_000)
    k = _K_MONTH.search(text)
    if k:
        lo = _num(k.group(1)) * 1000
        hi = _num(k.group(2)) * 1000 if k.group(2) else lo
        return _inr(lo * 12 / 100_000, hi * 12 / 100_000)
    return None


def _parse_foreign(text: str) -> Pay | None:
    unit = {"k": 1_000, "m": 1_000_000}
    for m in _FOREIGN.finditer(text):
        sym, code, lo_s, k1, _sym2, _code2, hi_s, k2, period, annually = m.groups()
        currency = _PREFIX_SYMBOLS.get(sym or "", "") or (code or "").upper()
        if not currency:
            continue
        lo = _num(lo_s) * unit.get((k1 or "").lower(), 1)
        hi = _num(hi_s) * unit.get((k2 or k1 or "").lower(), 1) if hi_s else lo
        when = (period or annually or "").lower()
        if when:
            factor = _PERIOD_FACTOR[when]
        elif lo >= 1000 and _PAY_WORDS.search(text[max(0, m.start() - 40) : m.start()]):
            factor = 1  # "Salary: £45k" — a pay word and a yearly-sized amount
        else:
            continue  # "$5k bonus", "raised $20M": not pay
        pay = _make(lo * factor, hi * factor, currency, 1_000, 5_000_000)
        if pay:
            return pay
    return None


def parse_pay(text: str | None) -> Pay | None:
    """The first stated pay range in `text` (INR checked first), per year; None if not stated."""
    if not text:
        return None
    low = text.lower()
    if not any(h in low for h in _HINTS):
        return None
    return _parse_inr(text) or _parse_foreign(text)


def convert(pay: Pay, to_currency: str, rates: dict[str, float]) -> Pay | None:
    """`pay` in `to_currency` using your rates (1 unit of X = rates[X] of `to_currency`).

    Same currency needs no rate; an unknown currency returns None (not compared)."""
    if pay.currency == to_currency:
        return pay
    rate = rates.get(pay.currency)
    if not rate:
        return None
    return Pay(pay.min * rate, pay.max * rate, to_currency)


def describe(pay: Pay, home: str | None, rates: dict[str, float]) -> str:
    """'$60k-$80k/yr (~53-70 LPA)' — the original, plus your currency when it differs."""
    if home is None or pay.currency == home:
        return pay.label()
    converted = convert(pay, home, rates)
    return f"{pay.label()} (~{converted.label()})" if converted else pay.label()


@dataclass(frozen=True)
class PayView:
    """How to show pay to you: your currency (from min_pay) and your exchange rates."""

    home: str | None = None
    rates: tuple[tuple[str, float], ...] = ()

    def describe(self, pay: Pay | None) -> str | None:
        return describe(pay, self.home, dict(self.rates)) if pay else None
