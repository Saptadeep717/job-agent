# Decision log

Statuses: **Proposed** (not yet confirmed by the user) · **Accepted** (confirmed) · **Superseded**.
Dates are when the decision was made in planning.

## D-001 Build a custom Python app (not chat-only workflow)
Status: Accepted (2026-12-16)
Context: Needs daily unattended runs, file outputs, dedupe and tracking; also intended as a portfolio project. Hiring season starts Jan 2027.
Decision: Python application, scheduled daily; single user in v1 but candidate-agnostic via config.
Consequences: ~2-week build; must keep scope tight (see roadmap cut-line).

## D-002 Hybrid build: own the core, reuse the edges
Status: Accepted (2026-12-16)
Decision: Write sources (ATS, Gmail), normalise/dedupe, filters, scoring, bullet-bank tailoring, validation, tracker and report ourselves. Reuse JobSpy for job-board scraping and an existing tool (workday-autofill or Simplify) for Workday forms, behind our own interfaces, with credits and licence checks (MIT/Apache OK; GPL/AGPL only as separate tools).

## D-003 Never log in to LinkedIn/Naukri; discovery is logged-out
Status: Accepted (2026-12-16)
Context: Logged-in automation risks account restriction; both sites' terms prohibit automation.
Decision: Use JobSpy logged-out at low volume (≈1 run/day, delays, first pages only, no proxies) plus job-alert emails read via Gmail API (read-only). If blocked, skip the source for the day.
Research: `docs/research/2026-12-16-linkedin-naukri-access.md`, `docs/research/2026-12-16-jobspy.md`

## D-004 LinkedIn Easy Apply and Naukri apply stay manual
Status: Accepted (2026-12-16)
Decision: The app prepares the tailored PDF and screening answers and opens the job page; the user fills and submits. No automation inside LinkedIn/Naukri. A browser autofill extension may be considered after v1.

## D-005 ATS forms: Playwright fills, stops before Submit
Status: Accepted (2026-12-16)
Decision: Greenhouse/Lever/Ashby handlers built in-house; Workday via reused tool. Unknown fields pause and ask the user.

## D-006 Human approval for every submission
Status: Accepted (2026-12-16)
Decision: No code path clicks the final Submit/Apply/Confirm. `Applied` is set only after user confirmation.

## D-007 Bullet bank + validator; no fabrication
Status: Accepted (2026-12-16)
Decision: Each real bullet is stored once with an ID, employer and true technology tags. Tailoring may select, reorder and lightly reword; it may not change technologies, employers, dates or numbers, nor add skills without evidence. A validator rejects violations. Moving work between employers or relabelling a technology (e.g. Node → Go) is forbidden.

## D-008 Resume variants: role focus × stack
Status: Accepted (2026-12-16)
Decision: Role focus (backend / AI / full-stack backend-heavy) decides section and bullet order; stack (Python / Node / language-neutral for Go / base) decides skills order and bullet picks. Both Python and Node in a JD → base. Non-target primary stacks are filtered out unless the JD is language-agnostic.

## D-009 Output filename and role tag
Status: Accepted (2026-12-16)
Decision: `{First}_{Last}_SDE1_{Company}.pdf`; role tag fixed to `SDE1`; company name sanitised (no spaces/special characters).

## D-010 Resume rendering via HTML → PDF instead of LaTeX
Status: Proposed (2026-12-17)
Context: The LaTeX compiler (tectonic) failed to install on the dev machine; an HTML template printed via Chromium produced a one-page PDF that passed text-extraction checks (pdfminer, pypdf).
Decision (proposed): Jinja2 HTML template → PDF via Playwright; automated one-page and parse checks after rendering.

## D-011 Data storage: PostgreSQL primary, Google Sheets mirror
Status: Proposed (2026-12-16)
Decision (proposed): PostgreSQL is the source of truth (dedupe, metrics); Sheets is a read-friendly mirror.

## D-012 Public repo with git-ignored private data
Status: Accepted (2026-12-17)
Decision: Repo is public. Candidate facts, bullet bank, resumes, tracker exports and generated output live in git-ignored `private/`; secrets in `.env`.

## D-013 Avoid unjustified infrastructure
Status: Accepted (2026-12-16)
Decision: No Kafka/Temporal/microservices for this workload (hundreds of jobs/day). cron/GitHub Actions + PostgreSQL (+ simple queue only if needed). Any addition must be justified by a measured need.

## D-014 Tooling: uv, ruff, mypy (strict), pytest, Alembic
Status: Accepted (2026-12-17)
Decision: uv manages Python 3.12 and dependencies with a lock file; ruff for lint/format; mypy strict; pytest; SQLAlchemy 2 + Alembic for schema; Typer CLI; pydantic-settings for config. Core dependencies approved by the user: httpx, pydantic, pydantic-settings, typer, sqlalchemy, alembic, psycopg, python-jobspy, anthropic, jinja2, playwright.
Note: Homebrew cannot install packages on the dev machine (outdated Command Line Tools), so uv was installed via pip into `~/.local/share/uv-venv`.

## D-015 No LLM in filtering; LLM only for judgment and writing
Status: Accepted (2026-12-17)
Decision: Discovery, parsing, dedupe, hard filters, variant selection, validation, rendering and tracking are plain code. LLM calls are limited to: (1) scoring jobs that passed the filters, (2) tailoring for Strong/Good matches, (3) on-demand drafts for free-text application questions, (4) optional fallback extraction when rules cannot parse a JD field.

## D-016 Scoring and tailoring run in Claude Code (`/triage`); no LLM API in v1
Status: Accepted (2026-12-17) — supersedes the earlier proposal of an OpenAI-primary provider chain.
Context: The user prefers no per-token API bill; they already use a Claude subscription and review jobs every morning.
Decision: The daily automated run is plain code (fetch → dedupe → filters → code pre-score → DB/Sheet). Scoring and tailoring are done interactively in Claude Code via a project `/triage` skill that reads pending jobs from the local DB through CLI commands (`pending`, `save-score`, `render`). All outputs pass the same code validators (schema-checked scores; bullet-bank validator for resumes). The `anthropic` dependency is removed; an optional `llm/` provider (e.g. the user's OpenAI key) may be added later for fully automatic runs.
Consequences: Not fully autonomous; subject to subscription usage limits; zero API cost; higher-quality model with human-in-the-loop review.

## D-017 Code pre-score and configurable triage caps
Status: Accepted (2026-12-17)
Decision: Filtered jobs get a deterministic pre-score (stack keyword overlap, title fit, freshness, company priority, location). `/triage` scores only the top `score_top_n` and tailors at most `tailor_top_n` jobs at or above `min_score_to_tailor` (defaults 15 / 5 / 65, set in `private/profile.yaml`, overridable per run).

## D-018 Pre-made resume versions instead of per-job tailoring
Status: Accepted (2026-12-17) — narrows D-007/D-008 and the tailoring step in D-016/D-017.
Context: Most tailoring value comes from role type and stack, not the individual company; per-job PDFs add review burden and risk.
Decision: Two user-approved resumes: **main** (backend + AI; AI-backend work leads, which is intended) and **full-stack** (backend-heavy, adds real frontend bullets). Plain code picks the version (full-stack keywords → full-stack; everything else → main; pure frontend roles are filtered out) and copies it as `{First}_{Last}_SDE1_{Company}.pdf`. `/triage` scores only (plus on-demand form answers). A weekly `gaps` report aggregates scoring gaps to guide what to learn/build next. Per-job tailoring may return later as an opt-in.
Consequences: Bullet bank / tailoring validator no longer needed for v1; resume sources live in git-ignored `private/resumes/`.

## D-019 Raw landing zone + curated DB (fetch all → snapshot → filter → store only passing jobs)
Status: Accepted (2026-12-17) — proposed by the user, refined together.
Decision: Every discovery run writes all fetched postings, untouched, to `private/raw/YYYY-MM-DD/run-<id>.jsonl.gz` (JSON Lines: safe for descriptions with commas/newlines) and the rejected ones with reasons to `run-<id>-rejected.csv` for review in Excel. Only postings that pass the rule filters (location, title, experience, stack) are deduplicated into PostgreSQL with experience/stack metadata and a pre-score. `job-agent refilter --days N` re-applies changed rules to saved snapshots without refetching. Snapshots older than 30 days are pruned (only dated folders inside `private/raw/`). The `filter_passed`/`filter_reasons` columns were dropped (migration `5da7785552ed`).
Consequences: DB holds only relevant jobs; filter mistakes are auditable and fixable by re-running rules. Raw storage ~6–8 MB/day gzipped.

## D-020 Manual, on-demand runs (no daily schedule); LinkedIn via Gmail alerts
Status: Accepted (2026-12-17) — supersedes the 9 AM schedule in the roadmap.
Context: Not deployed; scoring already happens interactively in Claude Code.
Decision: The user starts every run (`/triage` or `job-agent fetch`). `/triage` runs `fetch --if-stale 12` so it never fetches twice in a day. JobSpy searches back to the last successful fetch (24 h – 7 days) so skipped days lose nothing; company boards always list all open jobs. JobSpy uses Naukri + Indeed only; LinkedIn search (rate-limited, 75 s pauses) is replaced by Gmail job alerts. A launchd schedule can be added later if wanted.

## D-021 /triage rubric (ranks, never removes)
Status: Accepted (2026-12-17) — refines D-017.
Decision: Score = stack coverage 20 (required stacks you have ÷ required listed) + other must-haves 30 (proportional) + experience 20 (min yrs 0–1 → 20, 2 → 16, 3 → 10, not stated → 15) + role fit 20 (backend/AI 20, full-stack backend-heavy 16, platform 14, ML research 8, frontend-heavy 5) + location 10. A hard blocker caps at 49. Levels: ≥80 strong, 65–79 good, 50–64 possible, <50 low (renamed from not_eligible, migration `5c41af32b542`). Scores are validated by `save-score` (parts within limits, sum matches, blocker cap, level agrees). The code pre-score uses the same stack-coverage idea. Staffing agencies get a −25 pre-score penalty.

## D-022 LinkedIn/Naukri via alert emails read in /triage (Gmail connector) + manual import
Status: Accepted (2026-12-17)
Decision: During /triage, Claude searches only LinkedIn/Naukri alert senders through the Gmail connector (after the user authorises it), extracts link/title/company/location, and runs `job-agent import --source alert`. Users can paste links with `job-agent import` (source `manual`). LinkedIn descriptions are fetched once if allowed; the first 429 stops further calls. The Gmail API (read-only OAuth) remains an option for running outside Claude.

## D-023 Form filling: label-based, never submits, records only on confirmation
Status: Accepted (2026-12-17)
Decision: `job-agent fill` opens the ATS form in visible Chrome (Playwright, installed Chrome), fills empty text fields matched by label from candidate facts, uploads the chosen resume, inserts an approved cover-letter draft if present, and lists what needs the user. It never clicks a button. Applied is recorded only when the user confirms submission.

## D-024 Role- and country-agnostic configuration
Status: Accepted (2026-12-17)
Decision: Everything role- or country-specific is configuration: `targets.country` / `allow_remote` (replaces `allow_remote_india`; used for remote checks and JobSpy searches), `prescore.strong_title_keywords` and `prescore.stack_families` (replace hard-coded backend titles and Python/Node/Go families), `triage.role_fit` (replaces the backend-only role scale in the /triage rubric), region words in the verify script from the profile, and candidate-specific scoring notes in private `private/triage_notes.md` (moved out of the public skill). A data-scientist example profile is included and tested. The owner's own profile reproduces the previous ranking exactly.
Consequences: any role/country works by editing `private/profile.yaml`; no code changes needed.

## D-025 Monid (Google Jobs) as a separate, paid, on-request path
Status: Proposed (2026-12-17) — built and tested at the user's request; to be accepted after a few weeks of use.
Context: The free path misses many jobs listed on LinkedIn, Instahyre, Cutshort, Wellfound and company career pages. Monid (monid.ai) is a pay-per-call gateway to third-party data APIs; its `litescrape /google/jobs` endpoint returns Google Jobs results (10 per page, $0.00015 per call at the time of writing). A test on 2026-12-17 (7 searches x 3 pages, Bengaluru) found 57-61 jobs passing the filters that the free sources did not have, for about $0.003.
Decision: `job-agent fetch-monid` (and the `/monid` skill, which calls it once and then scores only Monid jobs) is the only way Monid runs; `fetch` and `/triage` never call it. Monid runs are tracked separately (`runs.stats.mode = "monid"`), so `/triage`'s `fetch --if-stale` is unaffected. Both `fetch-monid` and `/monid` skip fetching (no charge) if Monid ran in the last 12 h; `fetch-monid --force` overrides. Safeguards: per-run cost cap (default $0.02, checked before every call), a per-call price ceiling ($0.001, Monid `maxCost`), one retry for provider 5xx/timeouts (failed runs are not billed), an empty wallet (402) stops the run and keeps what was fetched, and no key means the command explains and exits. Jobs go through the same raw snapshot, rule filters, dedupe and pre-score (source `monid`, migration `7b2e4c9d1a3f`). The apply link is set only for a Greenhouse/Lever/Ashby form or the company's own careers site (host contains the company name, or Workday/SmartRecruiters/iCIMS/SuccessFactors/Taleo); otherwise the listing link is used. LinkedIn is reached only through Google Jobs results, never scraped directly (D-003).
Also: dedupe keys now drop domain endings in company names (`Trendlyne.com`), a company name at the start/end of the title, "hiring (for)" prefixes and city names in titles; `job-agent rekey` recomputes stored keys (conflicts are reported, never merged automatically).
Consequences: more coverage for a few cents a month; depends on a young third-party service (no published terms or retention policy found on 2026-12-17), so it stays optional and only search terms and city are sent.

## D-026 Plain names: /hunt and /deep-hunt
Status: Accepted (2026-12-17) — chosen by the user.
Decision: The Claude Code skills are renamed `/triage` → `/hunt` (free daily run) and `/monid` → `/deep-hunt` (paid, on request); the CLI command `fetch-monid` → `fetch-deep` (the old name stays as a hidden alias). Internal names are unchanged so existing data and profiles keep working: the `triage:` profile section, `private/triage_notes.md`, `private/triage/<date>/`, the `triage` Python package, the evaluator id and the `monid` source value. Earlier decisions keep their original wording.

## D-027 Minimum pay: ranked low, never removed
Status: Accepted (2026-12-17) — the minimum (kept in the private profile) and "use the midpoint" chosen by the user.
Context: The end-to-end test scored a ₹15–20k/month agency role 96 because the rubric had no pay check.
Decision: `pipeline/pay.py` reads the stated pay range with clear pay context into a **yearly amount + currency** (`jobs.pay_min/pay_max/pay_currency`; migrations `30776aa9da1f`, `4b8e1f2a9c3d` which carried LPA values over as INR). INR: LPA, lakh with a pay word or yearly period, ₹/Rs/INR per month/year, "25k/month". Other currencies (USD, EUR, GBP, CAD, AUD, SGD, AED, CHF by symbol or code): per year/month/hour/week, or a pay word before a yearly-sized amount. The minimum is `targets.min_pay`, written like a job post ("10 LPA", "$120k a year"); `min_pay_lpa` remains as the older form. Only the **same currency** is compared — no exchange rates (they go stale); other currencies are shown but not judged. A job whose stated range has a **midpoint** below the minimum gets −25 pre-score and must carry a blocker (cap 49); `save-score` refuses a score without one. Never removed for pay. Pay is parsed only for jobs that pass the filters (it is never a rejection reason), keeping filtering fast; real-data check: 3.7k of 12.9k postings state pay (mostly USD ranges on US roles), samples all correct.

## D-028 Outreach: drafts in your Gmail, never sent by the tool
Status: Deferred (2026-12-17) — built, then removed at the user's request the same day: emails in job posts are mostly careers/HR inboxes, which the user does not want; the target is the CEO/CTO, which needs the paid lookup. Kept as future scope (README) with this design; the removed code is archived privately (`private/archive/outreach-v1-2026-12-17/`, git-ignored; the `contacts` migration was rolled back).
Planned next version: domain (job link or Hunter domain-finder, free) → Hunter domain-search for executives (~$0.025 per 10) → email-verifier (~$0.012) → Claude drafts → Gmail draft with resume → tracking. Targets by company size (founders/CTO ≤ ~200 people; engineering leaders above). Careers/HR inboxes excluded.
Original scope as built:
Decision: `job-agent contacts <id>` collects work emails already written in the job post (free; junk such as noreply/privacy/support/accommodations removed) or ones the user adds, and prepares the matching resume as `First_Last_<tag>_<Company>.pdf` without changing the application status. The `/outreach` skill writes a 110–150-word email from resume facts only, shows it for approval, and saves it with `create_draft` (resume attached) in the user's connected Gmail; it never calls send/reply/forward. `outreach-mark <id> drafted|sent|replied|declined` records steps in a `contacts` table (migration `e0f12a9607e8`; `sent` requires a timestamp); `sent` sets a follow-up 7 days later, a second `sent` (the one follow-up) clears it. The workbook gains an Outreach sheet; follow-ups due include outreach. Paid lookup (Hunter via Monid) is deferred.

## D-029 Network resilience and speed
Status: Accepted (2026-12-17) — from the full repo review the user asked for.
Decision: `sources/http.get_json` retries idempotent GETs on timeouts/connection errors and HTTP 429/5xx (3 attempts, full-jitter exponential backoff capped at 8 s, `Retry-After` honoured and capped); 4xx are not retried. Company boards use it and are fetched in parallel (`HTTP_CONCURRENCY`, default 8). Monid waits a jittered backoff before its single retry. LinkedIn keeps "stop at the first 429" (D-003). Filtering uses a substring pre-check before each stack regex (identical results on 271k real checks). Measured on 84 boards / ~12.4k postings: ATS fetch 145 s → 75 s; filtering ~63 s → ~19 s. Also: the board-verification script retries the same way and reports "could not check" instead of wrongly calling a company unverified; saving a batch preloads known sightings/jobs (a few queries instead of 2 per job) and re-filtering eager-loads sightings (refilter of 3 days: >120 s → ~57 s); the package ships `py.typed` and `scripts/` is type-checked.
Logs: structured — `LOG_FORMAT=text` (logfmt) or `json`; fixed event names with fields via `extra` (`http_retry`, `board_failed`, `posting_skipped`, `run_finished`, …); stderr only, never secrets or personal data.

## D-030 Pay boost with your own exchange rates; remote roles open worldwide
Status: Accepted (2026-12-17) — proposed after the user suggested remote US jobs pay better.
Decision: the preference follows **pay, not currency**. `targets.pay_rates` (user-maintained, e.g. `{USD: 88}` for an INR minimum) converts stated pay into the minimum's currency; the pre-score gets −25 below the minimum, +5 at ≥ 1.5×, +10 at ≥ 2× (so a well-paid remote USD role rises, a $5/hour gig sinks). Currencies without a rate are shown but not compared; no exchange-rate service is called (rates would be another dependency and go stale silently). The /hunt rubric stays about fit; pay is shown (converted) and only below-minimum pay is a blocker. `targets.allow_remote_worldwide` (default false) also keeps remote roles whose location says Global/Worldwide/Anywhere/APAC — or a bare "Remote" whose description says "work from anywhere"/"hire globally"/"any time zone" — unless the location names another place ("Remote – US") or the text restricts it ("US only", "must be based in", "authorized to work in the United States"). Real data: 55 locations newly allowed, all "Remote, Global/APAC"; 7 Supabase roles passed all filters.

## D-031 Gmail job alerts via Google's API (read-only), independent of Claude
Status: Accepted (2026-12-17) — requested by the user.
Decision: `google-auth-oauthlib` desktop OAuth with scope `gmail.readonly`; one token per Google account in `private/google/` (0600, git-ignored); `gmail-login`, `gmail-accounts`, `gmail-logout`, `fetch-alerts` (alert senders only; LinkedIn always, Naukri if in `jobspy.sites`; links/title/company/location only; same import path, filters and dedupe; API calls via `get_json` retries). `/hunt` prefers it and falls back to Claude's connector. Alert-email parsing is heuristic and must be checked against real alerts.

## D-032 Optional morning schedule as a config toggle
Status: Accepted (2026-12-18) — the user wants manual now, scheduled later by a config change.
Decision: `job-agent daily` runs everything except scoring (database up — starting the container if needed — `fetch --if-stale 12`, Gmail alerts, tracker refresh; one failing step doesn't stop the next). `.env` `SCHEDULE_ENABLED` / `SCHEDULE_TIME` is the toggle; `job-agent schedule sync` (also run by `start.sh`) installs/updates/removes a per-repo launchd agent (`com.job-agent.daily.<hash>`) that runs `daily --scheduled`, which re-checks the toggle so "off" works immediately. macOS only (Linux: a printed cron line). Scoring (/hunt) is not scheduled: it needs the user's Claude session and judgment. Default off.

## D-033 Close jobs that disappear from company boards
Status: Accepted (2026-12-18) — chosen by the user from the suggested additions.
Decision: a Greenhouse/Lever/Ashby board lists all open jobs, so after a fetch any active job whose board posting is no longer listed — on a board that answered with at least one job — is closed: `is_active = false`, `jobs.closed_at` set (migration `f14bbc62148c`). Never deleted; scores and applications stay; a job listed again is reopened. Jobs seen only on search sources (Naukri, Indeed, alerts, Google Jobs) are never closed, because a missing search result proves nothing. Empty or failed board answers never close anything. The workbook shows "Posting closed" in Applications; closed jobs leave the to-do sheets.

## D-034 Richer form filling, Claude-drafted company answers, persistent fill profile
Status: Accepted (2026-12-18) — requested by the user.
Decision: `fill` handles native dropdowns, ARIA searchable dropdowns (open, type, pick a clearly matching `[role=option]`), radio groups, lone yes/no checkboxes and Yes/No `type=button` pairs. Options are chosen by `choose_option` (exact > all answer words > ≥50% coverage; ties = unclear → left to the user). New facts: `school`, `field_of_study`, `gpa`, `country`, `worked_here_before`, `past_employers`. "How did you hear" is derived from the job's earliest sighting (honest, per job). Demographic (EEO) questions and consent boxes are never filled or drafted. Unanswered questions are saved to `private/output/applications/job-<id>/questions.yaml`; Claude drafts answers from the job description, resume files and facts (no new claims; unknown facts/legal declarations → ASK), the user approves, and they are stored in `answers.yaml`, which `fill` uses (approved answers win over facts for that question). `fill` uses its own persistent Chrome profile (`BROWSER_PROFILE_DIR`, default `private/browser-profile`, 0700) to reduce CAPTCHAs. No stealth: automation flags are not hidden and CAPTCHAs are never solved (D-003). Per-field failures (e.g. React re-renders) are retried once after re-tagging, then handed to the user.

## D-035 Apply loop (/apply, scripts/jobs.sh), `jobs` list, How to apply, opt-in demographic answers
Status: Accepted (2026-12-18) — requested by the user.
Decision: `job-agent jobs [--only] [--json]` lists active jobs not yet applied to (scored first by score, then unscored by pre-score) with a *How to apply* label (`apply/channel.py`: "Form (Greenhouse) - fill works" / "LinkedIn - manual" / …), also added to the To score, Scored and All sheets, so jobs can be applied to without scoring. `/apply` project skill: start + `daily`, optional scoring via /hunt, numbered list by job ID (stable), per job: `apply`, `fill --dry-run` → Claude-drafted answers approved by the user → `fill --no-prompt` in the background (waits until the user closes the form tab), then `done` only when the user says they submitted. `scripts/jobs.sh`: the same loop in the terminal without Claude (interactive `fill`; exit code 3 = not an ATS form → `apply` + "Submitted?"). Demographic questions: answered only from `private/voluntary.yaml` with `enabled: true` (per-category answers, `default`, decline wordings matched); never drafted by Claude, never saved to questions.yaml; consent boxes never ticked. Supersedes D-034's "never filled" for demographic questions (now: never without opt-in).

## D-036 Generic updates: /update skill, CHANGELOG.md, example-file and compatibility rules
Status: Accepted (2026-12-19) — requested by the user (a friend runs their own install).
Decision: existing installs update with `git pull` → `/update` (Claude Code). The skill is generic: `start.sh` (dependencies + migrations), what's new from `CHANGELOG.md` entries since the last pull (git diff of the file), every **Action needed** line walked through, new settings found by comparing `private/*.yaml` and `.env` with `config/*.example.yaml` and `.env.example` (variant templates skipped), never overwriting private data. Rules (AGENTS.md): user-visible changes get a changelog entry (New / Changed / Action needed); every new private setting goes in its example file (enforced by `tests/unit/test_examples.py` for facts, voluntary and `.env`); renamed or reshaped settings keep accepting the old form. Personal changes belong in `private/` so pulls don't conflict.

## Pending decisions (need user input)
- Report channel: Telegram or email.
- Hosting: AWS EC2 or Railway.
- Go messaging side project scheduling (proposed for early Jan 2027).
