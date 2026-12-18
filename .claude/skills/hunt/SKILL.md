---
name: hunt
description: Daily job hunt for this repo (free) — fetch new jobs if the last fetch is over 12 h old, read LinkedIn/Naukri alert emails if allowed, score the top pending jobs against the candidate's real resume with the fixed rubric, save each score through the validated CLI, and present a ranked summary with apply links and resume versions. Use when the user says /hunt (formerly /triage), "hunt", "triage", "score today's jobs", or similar. Never runs the paid /deep-hunt. Optional argument: number of jobs (default from profile, 20).
---

# /hunt

Scores rank jobs; they never remove them. Never run `fetch-deep` here: Monid is paid and runs
only through `/deep-hunt` when the user asks (D-025); Monid jobs already pending are scored normally. Never apply to or submit anything, never edit resume
content, and never invent skills or facts. Run all commands from the repo root; uv lives at
`~/.local/bin/uv` if `uv` is not on PATH.

## 1. Fetch if stale (manual run, D-020)
```
uv run job-agent fetch --if-stale 12
```
Prints "skipped fetch" if a fetch succeeded in the last 12 h. Otherwise ~1.5 min (company boards +
the job sites in `jobspy.sites`; LinkedIn arrives via Gmail alerts). Report errors briefly;
continue regardless.

## 1b. Job-alert emails (LinkedIn / Naukri) from Gmail
**Preferred — job-agent's own Gmail access (D-031)** when `uv run job-agent gmail-accounts` lists
an account:
```
uv run job-agent fetch-alerts          # all signed-in accounts; read-only; alert senders only
```
It looks back to the last alert run (default 7 days, at most 14), imports the jobs through the
same filters, and prints per account how many alert emails and job links it found. "expired or
was revoked" → ask the user to run `uv run job-agent gmail-login` (a browser sign-in).

**Fallback — Claude's Gmail connector** (only if no account is signed in and a Gmail connector is
available in this session; ask before authorising). Privacy rules, stated the first time:
- Search ONLY alert senders; never open, read or quote any other email.
- Queries (N = days since the last fetch, at least 1):
  `from:jobalerts-noreply@linkedin.com newer_than:Nd` (always) and
  `from:naukri.com (subject:"job alert" OR subject:jobs) newer_than:Nd` (only if `naukri` is in
  the profile's `jobspy.sites`).
- Extract only job link, title, company, location; write `<url> | <title> | <company> | <location>`
  lines to `private/inbox/<YYYY-MM-DD>-alerts.txt`, then
  `uv run job-agent import --file private/inbox/<YYYY-MM-DD>-alerts.txt --source alert`.

LinkedIn descriptions are fetched once if LinkedIn allows; on a 429 the job is kept with the
email details (score it from title/company and say "description unavailable"). Links the user
pastes: `job-agent import <url> ...` (`--force` keeps one the filters reject).

## 2. Load the ground truth (read, don't assume)
- Candidate facts: the text of every resume file listed under `resumes.versions` in
  `private/profile.yaml`. These are the ONLY source of what the candidate has. If a skill is not
  there, it is a gap.
- Targets, thresholds and the role-fit table: `private/profile.yaml` (`targets`, `triage`).
- Candidate-specific notes, if the file exists: `private/triage_notes.md` (e.g. skills with only
  basic experience, or how to count certain work). Follow them.

## 3. Get the queue
```
uv run job-agent pending --limit <N> --json
```

## 4. Score each job with the rubric (sum 100)
Read the full description. Separate **required** from **nice-to-have**; only required items count
in the ratios. Nice-to-have items you lack go in `gaps`, not in the ratios.

| Part | Max | How |
|---|---|---|
| `stack` | 20 | required languages/runtimes you have ÷ required listed × 20 (round). Go/Python/Java/Node required, you have 3 → 15. None stated → 15. |
| `must_haves` | 30 | other required skills (frameworks, DBs, cloud, queues, AI tools) you have ÷ total × 30 (round). None stated → 20. |
| `experience` | 20 | minimum years required: 0–1 → 20, 2 → 16, 3 → 10, 4+ → 0, not stated → 15 |
| `role` | 20 | pick the closest kind of role in `triage.role_fit` (profile) and use its points |
| `location` | 10 | target city, or remote in `targets.country` → 10, else 0 |

**Blockers** (list them in `blockers`): the only required language/runtime is one the candidate
lacks; a hard requirement the resume clearly fails (e.g. "must have 4+ years Java"); **stated pay
below the minimum** — when the job's `pay` (yearly; `in_your_currency` shows it converted with
the profile's `pay_rates`) has a midpoint below `targets.min_pay`, add e.g.
`"pay 1.8-2.4 LPA, below the 10 LPA minimum"` (D-027; `save-score` refuses the score otherwise).
Pay that isn't stated, or is in a currency without a rate, is never a blocker. High pay is
already rewarded in the pre-score; don't add points for it in the rubric. Any blocker
caps the score at 49 → level `low`. The job stays in the tracker.

Score = sum of parts (or 49 if a blocker applies and the sum is higher). The CLI rejects any
mismatch — fix the arithmetic, never the rubric.

Write the JSON to `private/triage/<YYYY-MM-DD>/<job_id>.json` (git-ignored), then save:
```
uv run job-agent save-score <job_id> --file private/triage/<YYYY-MM-DD>/<job_id>.json
```
```json
{
  "breakdown": {"stack": 20, "must_haves": 15, "experience": 16, "role": 20, "location": 10},
  "score": 81,
  "must_haves_met": ["Python", "FastAPI", "PostgreSQL"],
  "gaps": ["Kubernetes", "gRPC"],
  "blockers": [],
  "dominant_stack": "python",
  "reasoning": "Core role on the candidate's main stack with matching production work; minimum years is a stretch but fair; lacks Kubernetes and gRPC."
}
```
`match_level` may be omitted (derived from the score). `reasoning`: 1–3 sentences, factual.

## 5. Summary for the user
1. One line: fetched/skipped, N scored, M still pending.
2. A table sorted by score: `#id | company | role | score | level | pay (if stated, in your
   currency) | top gap`. Remote roles open worldwide (location "Remote, Global/APAC"): mention
   that they're remote.
3. **Top 5**: apply link (`apply_url` or `url`) and the resume version `job-agent apply` will pick
   (a version's trigger keyword in the title, or 2+ in the description; else the default).
4. Low/blocked jobs in one line each with the blocker (they remain available).
5. Mention `uv run job-agent gaps --days 7` if many gaps repeat. To apply, the user can say
   `/apply` (guided loop: pick an ID, say done).
6. Last step — open the tracker on the Scored sheet (does nothing if the user turned it off):
   `uv run job-agent open-tracker`

## 6. Applying (when the user picks a job)
- `uv run job-agent apply <id>` — resume copy named for the company, link, form answers (ASK =
  unknown fact: ask the user, never guess).
- `uv run job-agent fill <id>` — opens the form in Chrome (its own saved profile), fills known
  fields — text, dropdowns, radio and Yes/No buttons, education, "how did you hear", "worked
  here before", approved answers — uploads the resume, saves unanswered questions, lists what
  the user must do; never submits. CAPTCHAs are solved by the user, never worked around. Asks "Did you submit?" and records Applied
  only on "yes". LinkedIn/Naukri links: manual (`apply` only).
- After the user submits elsewhere: `uv run job-agent done <id> [--ref <id>]`.

### Company-specific questions ("answer the questions for <id>")
1. If `private/output/applications/job-<id>/questions.yaml` doesn't exist (or is old), run
   `uv run job-agent fill <id> --dry-run` (headless, nothing submitted or recorded).
2. Read the questions, the job (`uv run job-agent show <id> --json`), the resume version files in
   `private/resumes/` and `private/facts.yaml`. Draft an answer for each question:
   - **Opinion / motivation** ("why us", "why this role"): 2–4 plain sentences, specific to the
     job description and company; no filler.
   - **Experience** ("a project you're proud of", "experience with X?"): only what the resume
     says — never new claims, numbers, employers or technologies. If the resume doesn't cover
     it, say so honestly (e.g. "No professional experience with X; I've used Y, which…") or ASK.
   - **Dropdown / radio questions** (`options` listed): answer with one of the options exactly.
   - **Facts the files don't contain** (CTC, address, nationality, dates, references) and
     **legal declarations** (right to work, sponsorship, conflicts of interest, relatives at the
     company, procurement/government roles): mark **ASK** and ask the user; never assume.
     `work_authorization` in facts may support a suggestion, but the user confirms it.
   - **Never** draft demographic questions (gender, race, veteran, disability) or tick consent
     boxes — those stay with the user. Skip optional questions that don't help (e.g. "Website"
     when there's no portfolio).
3. Show all drafts in one list; the user edits / approves. Only then write the approved ones to
   `private/output/applications/job-<id>/answers.yaml`, using each question's text exactly:
   ```yaml
   answers:
     "Why do you want to work at Acme? *": "…"
     "Do you have the legal right to work in India?": "Yes"
   ```
4. Tell the user to run `uv run job-agent fill <id>`; it fills facts + approved answers, they
   review, solve any CAPTCHA themselves, and click Submit.

### Cover letters (only when a form asks or the user requests one)
Write 150–220 words, plain and specific: why this role/company (from the job description), two
or three of the candidate's real achievements that match it (from the resume files only — no
new claims, numbers or technologies), and a short close. No "I am writing to express…" filler.
Show it to the user for approval, then save it to
`private/output/applications/job-<id>/cover_letter.txt`; `fill` puts it into the cover-letter box.
