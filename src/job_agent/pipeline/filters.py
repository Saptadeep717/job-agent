"""Rule-based filters (no LLM, D-015): location, title, experience, stack.

Lenient by design where text is ambiguous: a wrongly kept job costs one /hunt read,
a wrongly dropped job is lost (and only visible in rejected.csv).
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache

from job_agent.models import Job, JobSource
from job_agent.pipeline.pay import Pay, parse_pay
from job_agent.profile import Profile
from job_agent.stacks import canonical_stacks

_JOBSPY_SOURCES = {JobSource.LINKEDIN, JobSource.NAUKRI, JobSource.INDEED}

# "2-4 years", "2 to 4 yrs", "3+ years", "minimum 5 years", "0\u20131 year" (en dash)
_RANGE = re.compile(r"\b(\d{1,2})\s*(?:-|\u2013|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b", re.I)
_PLUS = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b", re.I)
_FRESHER = re.compile(r"\b(fresher|freshers|new grad|recent graduate|0\s*years?)\b", re.I)

# Stack terms whose plain word-boundary match is wrong or ambiguous.
_SPECIAL_STACK_PATTERNS = {
    "go": (
        r"\bgolang\b|\bgo\s*lang(?:uage)?\b|\b(?:in|with|using)\s+go\b"
        r"|(?:^|[,/(])\s*go\s*(?=[,/)]|$)"
    ),
    "golang": r"\bgolang\b",
    "c#": r"(?<![\w#])c#(?![\w#])",
    ".net": r"(?<![\w.])\.net\b|\basp\.net\b",
    "node.js": r"\bnode(?:\.js|js)?\b",
    "nodejs": r"\bnode(?:\.js|js)?\b",
}


@dataclass(frozen=True)
class FilterResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    experience_min: int | None = None
    experience_max: int | None = None
    stack_tags: list[str] = field(default_factory=list)  # target stacks found
    other_stacks: list[str] = field(default_factory=list)  # non-target stacks found (e.g. java)
    pay: Pay | None = None  # stated pay range, if any (never a reason to reject)


# Plain text that must appear for a term's pattern to match (checked with a fast substring test
# before running the regex, so most stacks cost almost nothing on a long description).
_STEMS = {
    "go": "go",
    "golang": "golang",
    "c#": "c#",
    ".net": ".net",
    "node.js": "node",
    "nodejs": "node",
}


def _has(term: str, text: str, low: str) -> bool:
    """Same result as `_word(term).search(text)`, but skips the regex when it cannot match."""
    stem = _STEMS.get(term, term).lower()
    return stem in low and _word(term).search(text) is not None


@lru_cache(maxsize=512)
def _word(term: str) -> re.Pattern[str]:
    if term in _SPECIAL_STACK_PATTERNS:
        return re.compile(_SPECIAL_STACK_PATTERNS[term], re.I | re.M)
    return re.compile(rf"(?<![\w]){re.escape(term)}(?![\w])", re.I)


def parse_experience(text: str) -> tuple[int | None, int | None]:
    """Smallest minimum and largest maximum years mentioned (lenient: benefit of the doubt)."""
    mins: list[int] = []
    maxs: list[int] = []
    for lo, hi in _RANGE.findall(text):
        a, b = int(lo), int(hi)
        if a <= b <= 30:
            mins.append(a)
            maxs.append(b)
    stripped = _RANGE.sub(" ", text)
    mins += [int(n) for n in _PLUS.findall(stripped) if int(n) <= 30]
    if _FRESHER.search(text):
        mins.append(0)
    if not mins:
        return None, None
    return min(mins), (max(maxs) if maxs else None)


def _location_ok(job: Job, profile: Profile) -> tuple[bool, str]:
    loc = (job.location or "").lower()
    if not loc:
        return True, ""
    if any(name in loc for target in profile.targets.locations for name in target.all_names()):
        return True, ""
    remote = "remote" in loc or "work from home" in loc
    country = profile.targets.country.lower()
    # JobSpy only searches the target country, so its "Remote" rows are in-country.
    in_country = country in loc or job.source in _JOBSPY_SOURCES
    if profile.targets.allow_remote and remote and in_country:
        return True, ""
    if profile.targets.allow_remote_worldwide and remote and _open_worldwide(job):
        return True, ""
    return False, f"location not targeted: {job.location}"


# A remote role abroad is kept only if the post says it's open worldwide / in your region AND
# nothing ties it to one country. "Remote" alone at a US company usually means US-only, and a
# location like "Remote - US" names the country, so both are left out.
_LOC_WORLD_WORDS = {"worldwide", "anywhere", "global", "globally", "apac", "asia", "pacific",
                    "international", "earth", "world"}  # fmt: skip
_LOC_FILLER = {"remote", "work", "from", "home", "wfh", "fully", "first", "or", "and", "the",
               "in", "of", "any", "location", "locations", "flexible", "hybrid"}  # fmt: skip
_DESC_WORLD = re.compile(
    r"\bwork from anywhere\b|\banywhere in the world\b|\bremote[- ]worldwide\b"
    r"|\bworldwide remote\b|\bhir(?:e|ing) (?:globally|worldwide|from anywhere)\b"
    r"|\bopen to (?:candidates|applicants|people) (?:worldwide|globally|anywhere|from anywhere)\b"
    r"|\bany time ?zone\b|\b(?:apac|asia[- ]pacific)\b",
    re.I,
)
_RESTRICTED = re.compile(
    r"\b(?:u\.?s\.?a?|united states|canada|uk|united kingdom|eu|europe|emea|latam)[- ]only\b"
    r"|\bonly (?:in|from) (?:the )?(?:u\.?s\.?a?|united states|canada|uk|eu|europe)\b"
    r"|\b(?:must|need to|required to) (?:be )?(?:based|located|resid(?:e|ing)|live) in\b"
    r"|\b(?:authori[sz]ed|eligible|legally able) to work in the (?:u\.?s|united states|uk)\b"
    r"|\bus[- ]based (?:candidates|applicants)\b|\bwithin the (?:u\.?s|united states)\b",
    re.I,
)


def _open_worldwide(job: Job) -> bool:
    loc = (job.location or "").lower()
    words = set(re.findall(r"[a-z]+", loc)) - _LOC_FILLER
    if words - _LOC_WORLD_WORDS:
        return False  # the location names a place (e.g. "Remote - US"): not open to you
    text = f"{job.location or ''}\n{job.description or ''}"
    if _RESTRICTED.search(text):
        return False
    return bool(words & _LOC_WORLD_WORDS) or bool(_DESC_WORLD.search(job.description or ""))


def _title_reasons(title: str, profile: Profile) -> list[str]:
    reasons = []
    matched = [k for k in profile.targets.title_keywords if _word(k).search(title)]
    if not matched:
        reasons.append("title not a target role")
    # Check exclusions outside the matched role phrase, so "Member of Technical Staff"
    # isn't excluded by "staff" while "Staff Software Engineer" still is.
    remainder = title
    for keyword in matched:
        remainder = _word(keyword).sub(" ", remainder)
    excluded = [w for w in profile.targets.exclude_title_words if _word(w).search(remainder)]
    if excluded:
        reasons.append(f"title excluded: {', '.join(excluded)}")
    return reasons


def evaluate(job: Job, profile: Profile) -> FilterResult:
    t = profile.targets
    reasons: list[str] = []

    ok, why = _location_ok(job, profile)
    if not ok:
        reasons.append(why)
    reasons += _title_reasons(job.title, profile)

    text = f"{job.title}\n{job.description or ''}"
    exp_min, exp_max = parse_experience(text)
    if exp_min is not None and exp_min > t.max_experience_years:
        reasons.append(f"needs {exp_min}+ years (max {t.max_experience_years})")

    low, title_low = text.lower(), job.title.lower()
    stack_tags = canonical_stacks([s for s in t.target_stacks if _has(s, text, low)])
    skip_in_title = [s for s in t.skip_stacks if _has(s, job.title, title_low)]
    skip_in_text = [s for s in t.skip_stacks if _has(s, text, low)]
    if skip_in_title:
        reasons.append(f"non-target stack in title: {', '.join(skip_in_title)}")
    elif skip_in_text and not stack_tags and job.description:
        reasons.append(f"non-target stack only: {', '.join(skip_in_text)}")

    return FilterResult(
        passed=not reasons,
        reasons=reasons,
        experience_min=exp_min,
        experience_max=exp_max,
        stack_tags=stack_tags,
        other_stacks=canonical_stacks(skip_in_text),
        # Pay never rejects a job, and only kept jobs need it: skip the parse for rejected ones.
        pay=None if reasons else parse_pay(job.description),
    )
