"""Fill an ATS application form in a visible Chrome window — never submits (D-005, D-006).

Fields are matched by their visible label / aria-label / placeholder / name, so the same
logic works on Greenhouse, Lever and Ashby. Only empty text fields are filled, only with
values from the candidate's facts; everything else is reported for the user to handle.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from playwright.sync_api import Page

from job_agent.facts import Facts

# Order matters: first matching rule wins (e.g. "first name" before generic "name").
FIELD_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bfirst\s*name\b|\bgiven name\b", re.I), "first_name"),
    (re.compile(r"\blast\s*name\b|\bsurname\b|\bfamily name\b", re.I), "last_name"),
    # Must START with name (so "Company name" / "School name" don't match).
    (re.compile(r"^\s*(full\s*|legal\s*|your\s*)?name\b", re.I), "full_name"),
    (re.compile(r"e-?mail", re.I), "email"),
    (re.compile(r"\bphone\b|\bmobile\b|\bcontact number\b", re.I), "phone"),
    (re.compile(r"linkedin", re.I), "linkedin_url"),
    (re.compile(r"github", re.I), "github_url"),
    (re.compile(r"portfolio|personal (web)?site|\bwebsite\b", re.I), "portfolio_url"),
    (re.compile(r"current (company|employer|organi[sz]ation)|^org$", re.I), "current_company"),
    (re.compile(r"current (title|role|designation)", re.I), "current_title"),
    (re.compile(r"notice period", re.I), "notice_period"),
    (re.compile(r"expected (ctc|salary|compensation|pay)", re.I), "expected_ctc"),
    (re.compile(r"current (ctc|salary|compensation|pay)", re.I), "current_ctc"),
    (re.compile(r"years? of (professional )?(work )?experience|total experience", re.I), "years"),
    (re.compile(r"\b(current )?(location|city)\b", re.I), "current_location"),
]
RESUME_LABEL = re.compile(r"resume|\bcv\b|curriculum", re.I)
COVER_LABEL = re.compile(r"cover letter|additional information|anything else", re.I)

# Collect every form control with a human-readable label and tag it for stable selection.
_COLLECT_JS = """
() => {
  const out = [];
  const els = document.querySelectorAll('input, textarea, select');
  els.forEach((el, i) => {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image'].includes(type)) return;
    const style = window.getComputedStyle(el);
    const hidden = (style.display === 'none' || style.visibility === 'hidden') && type !== 'file';
    if (hidden) return;
    el.setAttribute('data-ja-idx', String(i));
    let label = '';
    if (el.labels && el.labels.length) label = el.labels[0].innerText;
    if (!label) label = el.getAttribute('aria-label') || '';
    if (!label && el.getAttribute('aria-labelledby')) {
      const ref = document.getElementById(el.getAttribute('aria-labelledby'));
      if (ref) label = ref.innerText;
    }
    if (!label) label = el.getAttribute('placeholder') || el.getAttribute('name') || '';
    out.push({
      idx: String(i),
      tag: el.tagName.toLowerCase(),
      type,
      label: label.replace(/\\s+/g, ' ').trim(),
      required: el.required || el.getAttribute('aria-required') === 'true'
        || /\\*\\s*$/.test(label),
      value: el.value || '',
    });
  });
  return out;
}
"""
_TEXT_TYPES = {"text", "email", "tel", "url", "number", "input", "textarea", "search"}


@dataclass
class FillReport:
    filled: list[str] = field(default_factory=list)
    uploaded: list[str] = field(default_factory=list)
    needs_you: list[str] = field(default_factory=list)  # required fields left for the user


def values_from_facts(facts: Facts, today: date | None = None) -> dict[str, str]:
    """Only facts the user provided (or computed from them). Missing ones are absent."""
    first, _, last = (facts.full_name or "").partition(" ")
    raw: dict[str, str | None] = {
        "first_name": first or None,
        "last_name": last or None,
        "full_name": facts.full_name,
        "email": facts.email,
        "phone": facts.phone,
        "linkedin_url": facts.linkedin_url,
        "github_url": facts.github_url,
        "portfolio_url": facts.portfolio_url,
        "current_company": facts.current_company,
        "current_title": facts.current_title,
        "notice_period": facts.notice_period,
        "expected_ctc": facts.expected_ctc,
        "current_ctc": facts.current_ctc if facts.share_current_ctc else None,
        "years": facts.years_of_experience(today),
        "current_location": facts.current_location,
    }
    return {k: v for k, v in raw.items() if v}


def match_field(label: str) -> str | None:
    for pattern, key in FIELD_RULES:
        if pattern.search(label):
            return key
    return None


def fill_form(
    page: Page, facts: Facts, resume: Path, cover_letter: str | None = None
) -> FillReport:
    """Fill the currently loaded form. Never clicks any button."""
    report = FillReport()
    values = values_from_facts(facts)
    fields: list[dict[str, Any]] = page.evaluate(_COLLECT_JS)
    resume_done = False
    for f in fields:
        loc = page.locator(f'[data-ja-idx="{f["idx"]}"]')
        label = f["label"] or f["type"]
        if f["type"] == "file":
            if not resume_done and (
                RESUME_LABEL.search(label)
                or not any(RESUME_LABEL.search(x["label"]) for x in fields if x["type"] == "file")
            ):
                loc.set_input_files(str(resume))
                report.uploaded.append(f"{label} <- {resume.name}")
                resume_done = True
            elif f["required"]:
                report.needs_you.append(f"file: {label}")
            continue
        if f["type"] not in _TEXT_TYPES:  # select, radio, checkbox, date...
            if f["required"]:
                report.needs_you.append(f"{f['type']}: {label}")
            continue
        if f["value"]:
            continue  # never overwrite what's there
        if f["tag"] == "textarea" and COVER_LABEL.search(label):
            if cover_letter:
                loc.fill(cover_letter)
                report.filled.append(f"{label} <- cover letter")
            elif f["required"]:
                report.needs_you.append(f"textarea: {label} (no cover letter draft yet)")
            continue
        key = match_field(label)
        if key and key in values:
            loc.fill(values[key])
            report.filled.append(f"{label} <- {key}")
        elif f["required"]:
            report.needs_you.append(f"{f['type']}: {label}")
    return report
