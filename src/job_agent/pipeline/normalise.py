"""Normalisation and dedupe keys.

The same job seen on LinkedIn and on Greenhouse must collapse to one row.
"""

import re

from job_agent.profile import Location

_COMPANY_SUFFIXES = re.compile(
    r"\b(private|pvt|limited|ltd|llp|inc|incorporated|corp|corporation|co|"
    r"technologies|technology|tech|labs|software|solutions|india|in)\b\.?"
)
_DOMAIN_ENDING = re.compile(r"\.(com|io|ai|co|in|org|net|tech|app)\b")
_TITLE_NOISE = re.compile(r"\(.*?\)|\[.*?\]|\b(req|job)\s*(id)?\s*[:#]?\s*[\w-]*\d[\w-]*")
# Aggregator prefixes such as "Hiring for ...", "Acme is hiring ...", "Urgent opening: ...".
_HIRING = re.compile(
    r"\b(?:is\s+)?(?:urgently\s+)?hiring(?:\s+for)?\b|\burgent\s+opening\b|\bopening\s+for\b"
)
_ROMAN = {"i": "1", "ii": "2", "iii": "3"}


def normalise_company(name: str) -> str:
    s = _DOMAIN_ENDING.sub(" ", name.lower()).replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = _COMPANY_SUFFIXES.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or name.strip().lower()


def normalise_title(title: str, company: str | None = None, places: tuple[str, ...] = ()) -> str:
    """Comparable title. With `company`/`places`, also drops a company name and city names that
    job aggregators add ("Acme - Backend Engineer - Bangalore" == "Backend Engineer")."""
    s = title.lower()
    if company:
        for name in {company.lower().strip(), _DOMAIN_ENDING.sub("", company.lower()).strip()}:
            if len(name) >= 3:
                n = re.escape(name)  # only as a prefix/suffix: keep "SDE I, Amazon Pay"
                s = re.sub(rf"^\s*{n}(?=[\s|:,-])|(?<=[\s|:,-]){n}\s*$", " ", s)
    s = _HIRING.sub(" ", s)
    for place in places:
        s = re.sub(rf"\b{re.escape(place)}\b", " ", s)
    s = _TITLE_NOISE.sub(" ", s)
    s = re.sub(r"[^a-z0-9+#. ]+", " ", s)
    words = [_ROMAN.get(w, w) for w in s.split()]
    s = " ".join(words)
    s = re.sub(r"\bsoftware development engineer\b", "sde", s)
    s = re.sub(r"\bsde ?-? ?(\d)\b", r"sde \1", s)
    return re.sub(r"\s+", " ", s).strip()


def primary_city(location: str | None, known: list[Location]) -> str:
    """Map a free-text location to a canonical target city, 'remote', or a cleaned fallback."""
    if not location:
        return "unknown"
    low = location.lower()
    for loc in known:
        if any(alias in low for alias in loc.all_names()):
            return loc.name.lower()
    if "remote" in low:
        return "remote"
    first = re.split(r"[;,/|-]", low)[0]
    return re.sub(r"\s+", " ", first).strip() or "unknown"


def dedupe_key(company: str, title: str, location: str | None, known: list[Location]) -> str:
    places = tuple(sorted({a for loc in known for a in loc.all_names()}, key=len, reverse=True))
    title_key = normalise_title(title, company, places) or normalise_title(title)
    return f"{normalise_company(company)}|{title_key}|{primary_city(location, known)}"
