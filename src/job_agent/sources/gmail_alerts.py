"""Job-alert emails read straight from Gmail with Google's API (D-031): no Claude connector needed.

- Read-only: scope `gmail.readonly`. Nothing is sent, changed or deleted.
- Only alert senders are searched (LinkedIn job alerts; Naukri when it is in `jobspy.sites`).
- From each alert only job links, titles, companies and locations are kept; email content is not
  stored or logged.
- One saved sign-in (token) per Google account in `private/google/` (git-ignored), so several
  accounts can be signed in on one machine.

Setup (once): a Google Cloud OAuth client of type "Desktop app" saved as the file in
GOOGLE_CREDENTIALS_FILE, then `job-agent gmail-login`. See README "Gmail job alerts".
"""

import base64
import logging
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from job_agent.sources.http import get_json
from job_agent.sources.importer import ImportLine, linkedin_job_id

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
API = "https://gmail.googleapis.com/gmail/v1/users/me"
MAX_MESSAGES = 100  # per account per run; alerts are a few a day

LINKEDIN_QUERY = "from:jobalerts-noreply@linkedin.com"
NAUKRI_QUERY = 'from:naukri.com (subject:"job alert" OR subject:jobs OR subject:"jobs for you")'

_NAUKRI_JOB = re.compile(r"naukri\.com/job-listings-", re.I)
_SKIP_ANCHOR = re.compile(
    r"^(?:view(?: job)?|apply(?: now)?|see (?:all|more) jobs?|unsubscribe|manage|.*alert.*|"
    r"\d+ (?:new )?jobs?.*|learn more|help|linkedin|naukri)$",
    re.I,
)


class GmailError(Exception):
    """Sign-in or Gmail API problem the user has to act on."""


# --- sign-in and tokens -------------------------------------------------------------------------


def _token_path(token_dir: Path, email: str) -> Path:
    safe = re.sub(r"[^a-z0-9@._-]", "_", email.lower())
    return token_dir / f"token-{safe}.json"


def list_accounts(token_dir: Path) -> list[str]:
    """Google accounts signed in on this machine (from saved tokens)."""
    if not token_dir.is_dir():
        return []
    return sorted(
        p.name.removeprefix("token-").removesuffix(".json") for p in token_dir.glob("token-*.json")
    )


def _save(creds: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(creds.to_json(), encoding="utf-8")
    os.chmod(path, 0o600)  # the token grants mail read access: owner-only


def login(credentials_file: Path, token_dir: Path, timeout_s: float) -> str:
    """Open the browser for Google sign-in; save the token under the account's email."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not credentials_file.is_file():
        raise GmailError(
            f"OAuth client file not found: {credentials_file} (README: 'Gmail job alerts')"
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), SCOPES)
    creds = flow.run_local_server(port=0, open_browser=True, prompt="select_account")
    with httpx.Client(timeout=timeout_s, headers={"Authorization": f"Bearer {creds.token}"}) as c:
        email = str(get_json(c, f"{API}/profile").get("emailAddress", "")).lower()
    if not email:
        raise GmailError("signed in, but Gmail did not return the account address")
    _save(creds, _token_path(token_dir, email))
    return email


def logout(token_dir: Path, email: str) -> bool:
    path = _token_path(token_dir, email)
    if path.is_file():
        path.unlink()
        return True
    return False


def _credentials(token_dir: Path, email: str) -> Any:
    """Saved credentials, refreshed when expired (and saved again)."""
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    path = _token_path(token_dir, email)
    if not path.is_file():
        raise GmailError(f"{email} is not signed in: run `job-agent gmail-login`")
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)  # type: ignore[no-untyped-call]
    if not creds.valid:
        try:
            creds.refresh(Request())
        except RefreshError as exc:  # revoked, or a 7-day "testing" token expired
            raise GmailError(
                f"Google sign-in for {email} expired or was revoked: run `job-agent gmail-login`"
            ) from exc
        _save(creds, path)
    return creds


# --- reading alerts ----------------------------------------------------------------------------


@dataclass
class AlertFetch:
    account: str
    emails: int = 0
    lines: list[ImportLine] = field(default_factory=list)


class _Anchors(HTMLParser):
    """Visible text in order, with the link each piece belongs to (if any)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[tuple[str, str | None]] = []
        self._href: str | None = None
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script", "head", "title"):
            self._hidden += 1
        if tag == "a":
            self._href = dict(attrs).get("href")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script", "head", "title") and self._hidden:
            self._hidden -= 1
        if tag == "a":
            self._href = None

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if text and not self._hidden:
            self.items.append((text, self._href))


def _clean_url(url: str) -> str:
    li = linkedin_job_id(url)
    if li:
        return f"https://www.linkedin.com/jobs/view/{li}"
    return url.split("?")[0]


def extract_jobs(html: str) -> list[ImportLine]:
    """Job links in an alert email, with the title (link text) and the company / location
    written just after it ("Acme · Bengaluru, India"). Missing details are filled in later
    by the importer (LinkedIn public job page) where allowed."""
    parser = _Anchors()
    parser.feed(html)
    items = parser.items
    found: dict[str, ImportLine] = {}
    for i, (text, href) in enumerate(items):
        if not href or not (linkedin_job_id(href) or _NAUKRI_JOB.search(href)):
            continue
        url = _clean_url(href)
        line = found.get(url) or ImportLine(url=url)
        found[url] = line
        if line.title is None and not _SKIP_ANCHOR.match(text) and len(text) > 3:
            line.title = text
            following = [t for t, h in items[i + 1 : i + 4] if h is None or h == href]
            details = [p.strip() for t in following[:2] for p in re.split(r"\s+[·•|]\s+", t)]
            details = [d for d in details if d and not _SKIP_ANCHOR.match(d)]
            if details:
                line.company = line.company or details[0]
            if len(details) > 1:
                line.location = line.location or details[1]
    return list(found.values())


def _html_parts(payload: dict[str, Any]) -> Iterator[str]:
    """Decoded text/html parts of a Gmail message payload (any nesting)."""
    if payload.get("mimeType") == "text/html":
        data = (payload.get("body") or {}).get("data")
        if data:
            yield base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
    for part in payload.get("parts") or []:
        yield from _html_parts(part)


def fetch_alerts(
    token_dir: Path, email: str, queries: list[str], days: int, timeout_s: float
) -> AlertFetch:
    """Alert emails of the last `days` days → import lines (deduplicated by link)."""
    creds = _credentials(token_dir, email)
    headers = {"Authorization": f"Bearer {creds.token}", "Accept": "application/json"}
    with httpx.Client(timeout=timeout_s, headers=headers) as client:
        out = read_alerts(client, email, queries, days)
    log.info("gmail_alerts_read", extra={"emails": out.emails, "jobs": len(out.lines)})
    return out


def read_alerts(client: httpx.Client, email: str, queries: list[str], days: int) -> AlertFetch:
    """Search each alert query, read the matching emails, collect job links (no sign-in here)."""
    out = AlertFetch(account=email)
    seen: set[str] = set()
    for query in queries:
        params: dict[str, Any] = {"q": f"{query} newer_than:{days}d", "maxResults": 50}
        ids: list[str] = []
        while len(ids) < MAX_MESSAGES:
            page = get_json(client, f"{API}/messages", params)
            ids += [m["id"] for m in page.get("messages") or []]
            token = page.get("nextPageToken")
            if not token:
                break
            params["pageToken"] = token
        for mid in ids[:MAX_MESSAGES]:
            msg = get_json(client, f"{API}/messages/{mid}", {"format": "full"})
            out.emails += 1
            for html in _html_parts(msg.get("payload") or {}):
                for line in extract_jobs(html):
                    if line.url not in seen:
                        seen.add(line.url)
                        out.lines.append(line)
    return out


def alert_queries(sites: list[str]) -> list[str]:
    """LinkedIn always; Naukri only when the profile searches Naukri (India)."""
    return [LINKEDIN_QUERY] + ([NAUKRI_QUERY] if "naukri" in sites else [])


def gmail_error_message(exc: httpx.HTTPStatusError) -> str:
    """Readable message for common Gmail API failures."""
    code = exc.response.status_code
    if code == 401:
        return "Gmail rejected the sign-in (401): run `job-agent gmail-login` again"
    if code == 403:
        return (
            "Gmail refused access (403): is the Gmail API enabled in your Google Cloud project, "
            "and is this account a test user on the OAuth consent screen?"
        )
    return f"Gmail API error {code}"
