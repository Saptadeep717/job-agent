"""Fill an ATS application form in a visible Chrome window — never submits (D-005, D-006).

Questions are matched by their visible label / aria-label / placeholder / name, so the same
logic works on Greenhouse, Lever and Ashby. Answers come only from the candidate's facts, from
where the job was found ("how did you hear"), or from answers the user approved for this job
(answers.yaml). Text boxes, dropdowns, radio groups, searchable dropdowns and Yes/No buttons are
filled; an option is picked only when it clearly matches, otherwise the question is left for the
user. Demographic (EEO) questions are answered only from the user's opt-in file
(private/voluntary.yaml, `enabled: true`) and are never saved for Claude to draft. Consent
checkboxes and submit buttons are never touched.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

from job_agent.apply.answers import Question, label_key
from job_agent.apply.voluntary import Voluntary
from job_agent.facts import Facts

# Order matters: first matching rule wins (e.g. "first name" before generic "name").
FIELD_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"how did you (hear|find|learn|come across)|where did you (hear|find|see)"
                r"|source of (this )?application", re.I), "heard_from"),
    (re.compile(r"(have|did) you (ever )?(previously )?(worked|been employed|interned)"
                r"|previously (worked|been employed)|former (employee|intern)"
                r"|worked (here|for us) before", re.I), "worked_here"),
    (re.compile(r"relocat", re.I), "willing_to_relocate"),
    (re.compile(r"\bfirst\s*name\b|\bgiven name\b", re.I), "first_name"),
    (re.compile(r"\blast\s*name\b|\bsurname\b|\bfamily name\b", re.I), "last_name"),
    # Education before the generic name rule ("Name of your university").
    (re.compile(r"\b(schools?|university|college|institut(e|ion))\b", re.I), "school"),
    (re.compile(r"\bdegree\b|highest qualification", re.I), "degree"),
    (re.compile(r"\bdiscipline\b|\bmajor\b|field of study|speciali[sz]ation|\bbranch\b",
                re.I), "field_of_study"),
    (re.compile(r"\bc?gpa\b|\bgrades?\b", re.I), "gpa"),
    (re.compile(r"graduation year|year of (graduation|passing)|passing year|pass(ed)? ?out year",
                re.I), "graduation_year"),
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
    (re.compile(r"(current|present) (ctc|salary|compensation|pay)", re.I), "current_ctc"),
    (re.compile(r"years? of (professional )?(work )?experience|total experience", re.I), "years"),
    (re.compile(r"\b(current )?(location|city)\b", re.I), "current_location"),
    (re.compile(r"^\s*(current )?country( of residence)?\b", re.I), "country"),
]  # fmt: skip
# Voluntary self-identification: always the user's own choice, never filled or drafted.
EEO_LABEL = re.compile(
    r"gender|\brace\b|ethnic|veteran|disabilit|hispanic|latin[oax]|pronoun|sexual orientation"
    r"|transgender|demographic|^\s*sex\b",
    re.I,
)
RESUME_LABEL = re.compile(r"resume|\bcv\b|curriculum", re.I)
CONSENT_LABEL = re.compile(r"\bagree|consent|acknowledg|privacy|terms|confirm|certify", re.I)
COVER_LABEL = re.compile(r"cover letter|additional information|anything else", re.I)
# Other ways to say an answer, tried in order when a dropdown doesn't list the answer itself.
ALIASES: dict[str, list[str]] = {
    "Company website": ["careers page", "career page", "careers site", "company site",
                        "company career", "website"],
    "Naukri": ["naukri.com", "job portal", "job board"],
    "Indeed": ["job board", "job portal"],
    "Job board": ["job portal", "online job board", "google"],
    "LinkedIn": ["linkedin job", "linkedin.com"],
}  # fmt: skip

# Collect every form control with a human-readable label and tag it for stable selection.
_COLLECT_JS = """
() => {
  const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim();
  // Placeholder-ish labels that don't say what the question is ("Search schools..." does).
  const GENERIC = /^(search|start typing|type to search|select|choose)\\b[.…]*$/i;
  const labelOf = (el) => {
    let label = '';
    if (el.labels && el.labels.length) label = el.labels[0].innerText;
    if (!label) label = el.getAttribute('aria-label') || '';
    if (!label && el.getAttribute('aria-labelledby')) {
      const ref = document.getElementById(el.getAttribute('aria-labelledby').split(' ')[0]);
      if (ref) label = ref.innerText;
    }
    let weak = !clean(label) || GENERIC.test(clean(label));
    if (!clean(label)) label = el.getAttribute('placeholder') || el.getAttribute('name') || '';
    return [clean(label), weak];
  };
  // The question a radio/checkbox belongs to: fieldset legend, ARIA group label, or the
  // nearest label/legend above it that isn't itself an option's label.
  const questionOf = (el) => {
    const fs = el.closest('fieldset');
    const legend = fs && fs.querySelector('legend');
    if (legend) return clean(legend.innerText);
    const group = el.closest('[role=radiogroup], [role=group]');
    if (group) {
      const by = group.getAttribute('aria-labelledby');
      const ref = by && document.getElementById(by.split(' ')[0]);
      if (ref) return clean(ref.innerText);
      if (group.getAttribute('aria-label')) return clean(group.getAttribute('aria-label'));
    }
    return labelAbove(el);
  };
  // Nearest label/legend above the control, stopping once other questions come into view.
  const labelAbove = (el) => {
    let node = el.parentElement;
    const name = el.getAttribute('name');
    const other = (n) => Array.from(n.querySelectorAll('input, select, textarea')).some(
      (c) => c !== el && !(name && c.getAttribute('name') === name)
        && !['hidden', 'submit', 'button'].includes((c.getAttribute('type') || '').toLowerCase()));
    for (let depth = 0; depth < 6 && node; depth++, node = node.parentElement) {
      if (other(node)) break;  // reached other questions: this one has no group label
      for (const cand of node.querySelectorAll('label, legend')) {
        const ctl = cand.control;
        if (ctl && (ctl.type === 'radio' || ctl.type === 'checkbox')) continue;
        if (cand.querySelector('input[type=radio], input[type=checkbox]')) continue;
        if (clean(cand.innerText)) return clean(cand.innerText);
      }
    }
    return '';
  };
  const out = [];
  document.querySelectorAll('input, textarea, select').forEach((el, i) => {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image'].includes(type)) return;
    const style = window.getComputedStyle(el);
    const choice = type === 'radio' || type === 'checkbox';
    if ((style.display === 'none' || style.visibility === 'hidden') && type !== 'file'
        && !choice) return;
    // Hidden helper inputs behind custom dropdowns (react-select's required-value input).
    if (el.getAttribute('aria-hidden') === 'true' && type !== 'file') return;
    el.setAttribute('data-ja-idx', String(i));
    let [label, weak] = labelOf(el);
    if (/^[0-9a-f_-]{16,}$/i.test(label)) [label, weak] = ['', true];  // an internal id
    if (weak && !choice) label = labelAbove(el) || (GENERIC.test(label) ? '' : label);
    const role = (el.getAttribute('role') || '').toLowerCase();
    out.push({
      idx: String(i),
      tag: el.tagName.toLowerCase(),
      type,
      name: el.getAttribute('name') || '',
      label,
      question: choice ? questionOf(el) : '',
      weak,
      combobox: role === 'combobox' || el.hasAttribute('aria-autocomplete'),
      required: el.required || el.getAttribute('aria-required') === 'true'
        || /[*✱]\\s*$/.test(label),
      value: el.tagName === 'SELECT' ? (el.selectedIndex > 0 ? el.value : '') : (el.value || ''),
      checked: !!el.checked,
      options: el.tagName === 'SELECT'
        ? Array.from(el.options).slice(el.options[0] && !el.options[0].value ? 1 : 0)
            .map((o) => clean(o.text)).filter(Boolean)
        : [],
    });
  });
  return out;
}
"""
# Yes/No answered with two buttons (Ashby). Only type="button" — never anything that submits.
_YES_NO_JS = """
() => {
  const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim();
  const out = [];
  const seen = new Set();
  document.querySelectorAll('button').forEach((btn) => {
    const box = btn.parentElement;
    if (!box || seen.has(box)) return;
    const buttons = Array.from(box.children).filter((c) => c.tagName === 'BUTTON');
    const texts = buttons.map((b) => clean(b.innerText).toLowerCase());
    if (buttons.length !== 2 || !texts.includes('yes') || !texts.includes('no')) return;
    const kind = (b) => (b.getAttribute('type') || 'submit').toLowerCase();
    if (buttons.some((b) => kind(b) !== 'button')) return;
    seen.add(box);
    let question = '';
    let node = box.parentElement;
    for (let depth = 0; depth < 6 && node && !question; depth++, node = node.parentElement) {
      const inputs = node.querySelectorAll('input:not([type=hidden]), select, textarea');
      if (inputs.length || node.querySelectorAll('button').length > 2) break;  // other questions
      const cand = node.querySelector('label, legend');
      if (cand && clean(cand.innerText)) question = clean(cand.innerText);
    }
    const id = String(out.length);
    buttons.forEach((b) => {
      b.setAttribute('data-ja-yn', id + ':' + clean(b.innerText).toLowerCase());
    });
    out.push({
      id, question,
      answered: buttons.some((b) => b.getAttribute('aria-pressed') === 'true'
        || b.getAttribute('aria-checked') === 'true'),
    });
  });
  return out;
}
"""
_TEXT_TYPES = {"text", "email", "tel", "url", "number", "input", "textarea", "search"}
_OPTION_STOPWORDS = {"of", "the", "a", "an", "in", "and", "or", "i", "my", "at", "for", "to"}
_PLACEHOLDER = re.compile(r"^(select|choose|please select|--|—|-)", re.I)
_MAX_OPTIONS_SAVED = 40


@dataclass
class FillReport:
    filled: list[str] = field(default_factory=list)
    uploaded: list[str] = field(default_factory=list)
    needs_you: list[str] = field(default_factory=list)  # required questions left for the user
    voluntary: list[str] = field(default_factory=list)  # EEO questions, always the user's
    questions: list[Question] = field(default_factory=list)  # unanswered, for answers.yaml


def values_from_facts(
    facts: Facts, today: date | None = None, extra: dict[str, str | None] | None = None
) -> dict[str, str]:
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
        "country": facts.country,
        "school": facts.school,
        "degree": facts.degree,
        "field_of_study": facts.field_of_study,
        "gpa": facts.gpa,
        "graduation_year": str(facts.graduation_year) if facts.graduation_year else None,
        "willing_to_relocate": facts.willing_to_relocate,
        "worked_here": facts.worked_here_before,
        **(extra or {}),
    }
    return {k: v for k, v in raw.items() if v}


def match_field(label: str) -> str | None:
    for pattern, key in FIELD_RULES:
        if pattern.search(label):
            return key
    return None


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower().replace("'s", ""))
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words} - _OPTION_STOPWORDS


def choose_option(options: list[str], candidates: list[str]) -> int | None:
    """Index of the option that clearly matches the first possible candidate, else None.

    Exact text wins; then an option containing every word of the answer ("LinkedIn" ->
    "LinkedIn job post"); then the option most covered by the answer's words, at least half
    ("Bachelor of Engineering" -> "Bachelor's Degree"). A tie means unclear -> None.
    """
    usable = [(i, o) for i, o in enumerate(options) if o.strip() and not _PLACEHOLDER.match(o)]
    for cand in candidates:
        want, want_tokens = cand.strip().lower(), _tokens(cand)
        if not want_tokens:
            continue
        scored: list[tuple[float, int]] = []
        for i, opt in usable:
            have = _tokens(opt)
            if opt.strip().lower() == want:
                score = 3.0
            elif have and want_tokens <= have:
                score = 2.0
            elif have:
                score = len(have & want_tokens) / len(have)
            else:
                score = 0.0
            if score >= 0.5:
                scored.append((score, i))
        if not scored:
            continue
        scored.sort(reverse=True)
        if len(scored) == 1 or scored[0][0] > scored[1][0]:
            return scored[0][1]
    return None


def _candidates(value: str) -> list[str]:
    return [value, *ALIASES.get(value, [])]


_ACTION_TIMEOUT_MS = 8_000


def _retry[**P, R](page: Page, action: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
    """Run a browser action; if the page re-rendered under us (React boards hydrate after
    load), re-tag the controls and try once more. A second failure propagates."""
    try:
        return action(*args, **kwargs)
    except PlaywrightError:
        page.evaluate(_COLLECT_JS)
        return action(*args, **kwargs)


def _visible_options(page: Page) -> Locator:
    return page.locator("[role=option]:visible")


def _pick_from_combobox(page: Page, box: Locator, candidates: list[str]) -> tuple[bool, list[str]]:
    """Open a searchable dropdown, click the clearly matching option. Returns (picked, options)."""
    box.click()
    page.wait_for_timeout(300)
    options = _visible_options(page).all_inner_texts()
    choice = choose_option(options, candidates) if candidates else None
    if choice is None and candidates:  # long lists (schools) load as you type
        box.press_sequentially(candidates[0][:40], delay=15)
        page.wait_for_timeout(900)
        options = _visible_options(page).all_inner_texts()
        choice = choose_option(options, candidates)
    if choice is not None:
        _visible_options(page).nth(choice).click()
        return True, options
    box.fill("")
    box.press("Escape")
    return False, options


def fill_form(
    page: Page,
    facts: Facts,
    resume: Path,
    cover_letter: str | None = None,
    *,
    extra: dict[str, str | None] | None = None,
    answers: dict[str, str] | None = None,
    voluntary: Voluntary | None = None,
) -> FillReport:
    """Fill the currently loaded form. Never clicks a submit button.

    `extra`: per-job values (heard_from, worked_here). `answers`: approved answers for this
    job keyed by `label_key(question)`; they take precedence over facts for that question.
    `voluntary`: the user's opt-in self-identification answers; without it (or with
    `enabled: false`) those questions are left alone.
    """
    report = FillReport()
    page.set_default_timeout(_ACTION_TIMEOUT_MS)  # one stuck field must not hang the run
    values = values_from_facts(facts, extra=extra)
    answers = answers or {}
    opted_in = voluntary or Voluntary()

    def answer_for(question: str) -> list[str]:
        if label_key(question) in answers:
            return [answers[label_key(question)]]
        if EEO_LABEL.search(question):  # only ever from the user's opt-in file
            return opted_in.answer_for(question)
        key = match_field(question)
        return _candidates(values[key]) if key and key in values else []

    def unanswered(question: str, kind: str, required: bool, options: list[str] = []) -> None:  # noqa: B006
        if EEO_LABEL.search(question):  # never saved for Claude to draft
            report.voluntary.append(question)
            return
        report.questions.append(Question(question, kind, required, options[:_MAX_OPTIONS_SAVED]))
        if required:
            report.needs_you.append(f"{kind}: {question}")

    fields: list[dict[str, Any]] = page.evaluate(_COLLECT_JS)
    groups: dict[str, list[dict[str, Any]]] = {}
    seen: set[str] = set()
    resume_done = False
    for f in fields:
        loc = page.locator(f'[data-ja-idx="{f["idx"]}"]')
        label = f["label"] or f["type"]
        try:
            if f["type"] in ("radio", "checkbox"):
                groups.setdefault(f["name"] or f["question"] or f["idx"], []).append(f)
                continue
            if f["type"] != "file":
                if not f["label"]:
                    continue  # nothing says what it asks (layout helpers): never guessed
                if f["weak"] and label_key(label) in seen:
                    continue  # e.g. the search box inside the "Country" dropdown
                seen.add(label_key(label))
            if EEO_LABEL.search(label) and not answer_for(label):
                report.voluntary.append(label)
                continue
            if f["type"] == "file":
                if not resume_done and (
                    RESUME_LABEL.search(label)
                    or not any(
                        RESUME_LABEL.search(x["label"]) for x in fields if x["type"] == "file"
                    )
                ):
                    _retry(page, loc.set_input_files, str(resume))
                    report.uploaded.append(f"{label} <- {resume.name}")
                    resume_done = True
                elif f["required"]:
                    report.needs_you.append(f"file: {label}")
                continue
            if f["value"]:
                continue  # never overwrite what's there
            if f["tag"] == "select":
                choice = choose_option(f["options"], answer_for(label))
                if choice is not None:
                    _retry(page, loc.select_option, label=f["options"][choice])
                    report.filled.append(f"{label} <- {f['options'][choice]}")
                else:
                    unanswered(label, "select", f["required"], f["options"])
                continue
            if f["combobox"]:
                picked, options = _retry(page, _pick_from_combobox, page, loc, answer_for(label))
                if picked:
                    report.filled.append(f"{label} <- (picked from list)")
                else:
                    unanswered(label, "dropdown", f["required"], options)
                continue
            if f["type"] not in _TEXT_TYPES:  # date, month, color...
                unanswered(label, f["type"], f["required"])
                continue
            if (
                f["tag"] == "textarea"
                and COVER_LABEL.search(label)
                and label_key(label) not in answers
            ):
                if cover_letter:
                    _retry(page, loc.fill, cover_letter)
                    report.filled.append(f"{label} <- cover letter")
                else:
                    unanswered(label, "cover letter", f["required"])
                continue
            candidates = answer_for(label)
            if candidates:
                _retry(page, loc.fill, candidates[0])
                report.filled.append(f"{label} <- {match_field(label) or 'approved answer'}")
            else:
                unanswered(label, f["tag"] if f["tag"] == "textarea" else "text", f["required"])

        except PlaywrightError as exc:  # field changed or vanished: hand it to the user
            report.needs_you.append(f"could not fill {label!r}: {str(exc).splitlines()[0]}")
    for members in groups.values():
        try:
            _fill_choice_group(page, members, answer_for, report, unanswered)
        except PlaywrightError as exc:
            report.needs_you.append(f"could not fill a choice: {str(exc).splitlines()[0]}")
    try:
        _fill_yes_no(page, answer_for, report, unanswered)
    except PlaywrightError as exc:
        report.needs_you.append(f"could not fill a Yes/No question: {str(exc).splitlines()[0]}")
    return report


def _fill_choice_group(page: Page, members: list[dict[str, Any]], answer_for: Any,
                       report: FillReport, unanswered: Any) -> None:  # fmt: skip
    first = members[0]
    lone = len(members) == 1  # a single checkbox is its own question ("I agree to ...")
    order = ("label", "question") if lone else ("question", "label")
    question = first[order[0]] or first[order[1]]
    required = any(m["required"] for m in members)
    if EEO_LABEL.search(question) and not answer_for(question):
        report.voluntary.append(question)
        return
    if not question and not any(m["label"] for m in members):
        return  # unlabelled widget internals
    if any(m["checked"] for m in members):
        return  # already answered
    options = [m["label"] for m in members]
    if first["type"] == "checkbox":
        # A lone "Have you worked here before?" box: "No" means leave it unchecked.
        yes_no = None if CONSENT_LABEL.search(question) else answer_for(question)
        choice = choose_option(["Yes", "No"], yes_no) if lone and yes_no else None
        if choice == 1:
            report.filled.append(f"{question} <- No (left unchecked)")
        elif choice == 0:
            page.locator(f'[data-ja-idx="{first["idx"]}"]').check(force=True)
            report.filled.append(f"{question} <- Yes (checked)")
        else:  # consent, declarations, multi-select: always the user's
            unanswered(question, "checkbox", required, [] if lone else options)
        return
    choice = choose_option(options, answer_for(question))
    if choice is None:
        unanswered(question, "radio", required, options)
        return
    page.locator(f'[data-ja-idx="{members[choice]["idx"]}"]').check(force=True)
    report.filled.append(f"{question} <- {options[choice]}")


def _fill_yes_no(page: Page, answer_for: Any, report: FillReport, unanswered: Any) -> None:
    for group in page.evaluate(_YES_NO_JS):
        question = group["question"]
        if group["answered"] or not question:
            continue
        if EEO_LABEL.search(question) and not answer_for(question):
            report.voluntary.append(question)
            continue
        choice = choose_option(["Yes", "No"], answer_for(question))
        if choice is None:
            unanswered(question, "yes/no", False, ["Yes", "No"])
            continue
        text = ["Yes", "No"][choice]
        page.locator(f'[data-ja-yn="{group["id"]}:{text.lower()}"]').click()
        report.filled.append(f"{question} <- {text}")
