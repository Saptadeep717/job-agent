# Status

Last verified: 2026-12-18

## Current focus
**v1 is complete** (2026-12-18), plus D-034 (richer form filling, Claude-drafted company answers,
persistent fill profile) and D-035 (`/apply` loop, `scripts/jobs.sh`, `jobs` list, How to apply,
opt-in demographic answers) and D-036 (`/update`, `CHANGELOG.md`, update rules) — uncommitted, awaiting the user's commit. The database was reset for a fresh start (backup in
`private/backups/`). Next: the user commits, then uses it daily (`./scripts/start.sh` → `/hunt`);
pick the next feature from `docs/roadmap.md`.

## Done
- Planning and design (pipeline, sources, safety rules) — see `project-context/`.
- Research: JobSpy, LinkedIn/Naukri access options, existing autofill tools — see `docs/research/`.
- Candidate base resume finalised and parse-checked (stored outside the repo; data to be copied into `private/`).
- Knowledge-system docs created.
- **Scaffold (2026-12-17):** uv project (Python 3.12, `uv.lock`), `src/job_agent/` package (config with validated settings, structured logging, `Job` model + status enums, DB engine/session, Typer CLI with `version` and `check-config [--db]`), Alembic configured to read the DB URL from settings, Docker Compose PostgreSQL 16, GitHub Actions CI, README.

- **Tracker schema (2026-12-17):** tables `companies`, `jobs`, `job_sightings`, `evaluations`, `applications`, `runs` (`tracker/models.py`); migration `a281d24dddc5`. DB-enforced rules: unique dedupe key, unique (source, source_job_id), one application per job, score/prescore 0–100, valid enum values, `applied` requires `applied_at`.
- **Decisions locked:** D-015 (no LLM in filtering), D-016 (scoring/tailoring via Claude Code `/hunt`; `anthropic` dependency removed), D-017 (pre-score + caps 15/5/65).

- **Step 1 (2026-12-17):** `profile.py` (validated candidate profile: targets, filters, resume versions, triage, JobSpy search) + `config/profile.example.yaml` + `private/profile.yaml`; `scripts/verify_ats_boards.py` checked 158 candidate companies against public Greenhouse/Lever/Ashby APIs → 68 verified boards (42 with India jobs now) in `private/companies.yaml`; 90 unverified (other ATS or own career sites — covered via JobSpy/Gmail alerts). `scripts/render_resume.py` + `scripts/wrap_report.py` for resumes.

- **Step 2 (2026-12-17):** `sources/ats.py` (Greenhouse/Lever/Ashby parsers; field names taken from live responses), `sources/jobspy_source.py` (LinkedIn/Naukri/Indeed, logged out; LinkedIn paced 75 s apart and dropped for the day after two consecutive 429s), `pipeline/normalise.py` (company/title/city dedupe keys), `pipeline/region.py` (India/target-city check before saving), `tracker/repository.py` (idempotent upsert, cross-source dedupe, prefers official ATS links), `pipeline/discover.py` + CLI `job-agent fetch [--sources ats,jobspy] [--company X] [--dry-run]`; every run recorded in `runs`. Migration `803bc6b36d58`: job title/location/dedupe_key → TEXT (a real posting listed 17 cities). Priority (dream) companies added to the profile.
- **First live runs (2026-12-17):** ATS — 84/84 boards OK, 12,425 postings fetched, 1,093 in region, 1,004 unique saved; re-run added 0 (idempotent). JobSpy (before pacing fix) — 370 postings, 236 new (Naukri 175, Indeed 150, LinkedIn 45); LinkedIn returned 429 after the first search. Paced re-run ~40 min later: Naukri 175 + Indeed 150 (22 new, 303 already known), LinkedIn 429 twice → skipped for the day by the new fallback (likely still in cooldown from the earlier burst). Re-check on the next cold daily run; LinkedIn coverage should rely mainly on Gmail job alerts.

- **Step 3 / D-019 (2026-12-17):** `pipeline/filters.py` (location incl. remote-India, title keywords with exclusions checked outside the matched role phrase, experience parsing, target/skip stack detection — Java≠JavaScript, Go needs context), `pipeline/prescore.py` (stack 30, title 25, priority company 20, freshness 15, experience 10), `pipeline/rawstore.py` (JSONL.gz snapshots, rejected.csv, 30-day prune), CLI `refilter --days N`. Test data cleared (user-approved) and refetched: 12,766 postings → 58 passed after a rejected.csv audit added missing title keywords (golang/python/node.js developer, forward deployed engineer) and fixed "Member of Technical Staff". Experience filter audited: no entry-level titles wrongly dropped.

- **Step 4 (2026-12-17):** CLI `fetch --if-stale H`, `pending [--json]`, `save-score <id> --file`, `show <id>`, `gaps --days N`; `triage/score.py` (validated rubric contract; the 5 agreed worked examples are unit tests); `tracker/queries.py`; JobSpy lookback = time since last successful fetch (24 h–7 d); JobSpy sites Naukri + Indeed; `refilter` deactivates stored jobs whose postings now fail (never deletes); staffing-agency −25 pre-score; stack-coverage pre-score; project skill `.claude/skills/hunt/SKILL.md`. Migration `5c41af32b542` (not_eligible → low, `evaluations.breakdown`; hand-written CHECK change, upgrade/downgrade round-trip verified). Live: 37 jobs pending, top = OpenAI Applied AI Engineer (80).

- **Step 5 (2026-12-17):** `job-agent apply <id> [--resume main|fullstack] [--no-open]` (picks version: trigger in title or ≥2 in description → full-stack; renders+checks the version PDF only when its HTML changed; copies to `private/output/applications/<date>/{First}_{Last}_SDE1_{Company}.pdf`; opens link + reveals file; shows form answers from `private/facts.yaml`, unknowns as ASK; warns if unscored or same company applied within 30 days), `done <id> [--ref]` (Applied + 7-day follow-up; refuses duplicates), `skip <id>`, `mark <id> interview|rejected`, `tracker`. Resume rendering moved into `job_agent.resume` (scripts are thin wrappers); pypdf/pdfminer are runtime deps. Fixed: filenames kept company capitalisation (OpenAI, MongoDB). Live: `apply 15` → `First_Last_SDE1_OpenAI.pdf` in ~4 s.

- **Step 6 as A+D (2026-12-17):** `job-agent import [urls] [--file] [--source alert|manual] [--force] [--no-fetch]`; `sources/importer.py` (lines `url | title | company | location`; LinkedIn description fetched once if allowed, first 429 stops further LinkedIn calls; email details kept); `/hunt` skill step 1b reads LinkedIn/Naukri alert emails via the Gmail connector (alert senders only, asks before authorising). New source `manual` (migration `1944c5b36303`, hand-written CHECK, round-trip verified). Gmail API (C) deferred.
- **Step 8 (2026-12-17):** `job-agent fill <id> [--dry-run]` (`apply/form.py`): label-based filling for Greenhouse/Lever/Ashby in visible Chrome via Playwright (installed Chrome, no browser download); fills only empty text fields from facts, uploads resume, fills cover letter if a draft exists, reports what needs the user; never clicks submit; records Applied only if the user answers yes. Facts gained current company/title and decimal years. Live dry runs on real forms: Greenhouse (Glean) 5 fields + resume, Lever (Paytm) 7 + resume, Ashby (OpenAI) 3 + resume; nothing submitted. Fixed: Lever never goes network-idle → wait for form fields instead.

- **Step 7 (2026-12-17):** `job-agent report [--hours N]` (spec summary: discovered, strong/good, rejected, prepared, applied, pending, top 5 not yet applied with resume version, blockers incl. missing facts and source errors; saved to `private/reports/<date>.md`) and `job-agent export [-o path]` (whole tracker as CSV with the spec's columns). Live Google Sheet sync skipped by decision (CSV import covers it).

- **Monid / D-025 (2026-12-17, Proposed):** `sources/monid.py` (Google Jobs via Monid `litescrape /google/jobs`; cost cap per run, per-call price ceiling, one retry on provider 5xx, clean stop on empty balance), `job-agent fetch-deep` (dry run, pages, cost cap, all cities, `--if-stale` tracked separately from `fetch`), `pending --source`, `/deep-hunt` skill, `job-agent rekey`. Source `monid` (migration `7b2e4c9d1a3f`). Dedupe: domain endings in company names, company name at title start/end, "hiring (for)", city names in titles. Apply link only for ATS forms or the company's own site (fixed after the first live run picked job-site links). Live: dry run free; real run 22 calls, $0.00315, 179 fetched → 61 passed → 61 new; balance $0.9939. `rekey` updated 1 stored key, no conflicts. Follow-ups: `export` now writes a formatted Excel workbook by default (openpyxl; Summary/To score/Scored/Applied/All, links, colours; `--csv` keeps CSV); `pending`, `tracker`, `show`, `gaps` and `fetch-deep` print rich tables (rich). stack tags merge spellings (`stacks.py`: nodejs→node.js, golang→go, …; also in pre-score families, so a stack is never counted twice; stored jobs refreshed with `refilter --days 3`, 32 fixed). tracker workbook: one fixed file `private/output/job-tracker.xlsx` refreshed automatically after every data-changing command (`AUTO_EXPORT`, `TRACKER_FILE`; refresh failures never fail the command), new **Applications** sheet (prepared on, applied on, follow-up, last update, resume file), link columns show the full URL (VS Code Excel Viewer does not open embedded links), dates in the user's timezone, Summary top-10 moved to its own columns; **By day** sheet (found / scored / prepared / applied per day + companies applied to, totals; `scored_on` export column); VS Code extension `GrapeCity.gc-excelviewer` installed on the dev machine. `fetch-deep` also skips if Monid ran within 12 h (`--force` to fetch again); `export` CSV gained a `sources` column.

- **Rename + end-to-end test (2026-12-17, D-026):** skills `/triage` → `/hunt`, `/monid` → `/deep-hunt`, CLI `fetch-monid` → `fetch-deep` (old name hidden alias). E2E run of both skills: `/hunt` fetch (84/84 boards, 9 new), 5 jobs scored and saved, validator rejected a wrong total, `apply 7` + `fill 7 --dry-run` (Ashby: 3 fields + resume, nothing submitted), tracker auto-refreshed; `/deep-hunt` fetch skipped within 12 h (no charge), 5 Monid jobs scored (blocker cap 49 worked). Bugs found and fixed with regression tests: (1) "Prepared" counted scored jobs → new `applications.prepared_at` (migration `9c4d2e7f1b6a`, backfilled from the resume path, round-trip OK); (2) job-site links (Wellfound, Cutshort, Instahyre, BeBee, …) were labelled "company careers site" → named job sites; (3) `fill` created a prepared record before refusing a non-ATS link → checks the link first. Test records from `apply 7` reset.
- **Rubric gap seen in E2E (not changed):** a ₹15–20k/month agency role scored 96 because the rubric has no pay/seniority-down check; noted in its reasoning.

- **Pay rule (D-027) + outreach (D-028), 2026-12-17:** `pipeline/pay.py` (INR ranges with pay context; a real-data check on 25k postings found one misread — "budget of ₹50L" — fixed; a substring pre-check cut parsing from 16.7 s to 4.8 s per 13k postings), the user's minimum in the private profile, −25 pre-score and a required blocker below the midpoint (`save-score` refuses otherwise), pay columns (migration `30776aa9da1f`), Monid salary chip kept; job #796 re-scored 96 → 49. Outreach (D-028) was built and then **removed at the user's request** (job-post emails are mostly careers inboxes; the goal is CEO/CTO emails via a paid lookup) — now future scope; code archived in `private/archive/outreach-v1-2026-12-17/`, `contacts` migration rolled back. `show --json` kept. Gmail connector not connected yet, so alert import is untested live.

- **Full repo review (2026-12-17, D-029):** retries with jittered exponential backoff + `Retry-After` for board GETs (`sources/http.get_json`), Monid backoff before its retry, boards fetched in parallel (`HTTP_CONCURRENCY`), stack-regex pre-check (0 differences on 271k real checks), `<style>/<script>` no longer leak into descriptions, pay rule warns outside India, JobSpy default sites `[indeed]`, skills/setup made country-neutral (+ min pay question), CI: unit job uses project defaults (no browser tests) + new PostgreSQL integration job. Measured: full fetch 211 s → 100 s (ATS 145 → 75 s, filtering ~63 → ~24 s). No personal data in tracked files.

- **Follow-up review (2026-12-17):** pay in any currency (`min_pay` such as `"10 LPA"` or `"$120k a year"`, same-currency comparison, migration `4b8e1f2a9c3d` carried LPA data over; pay parsed only for kept jobs), structured logs (`LOG_FORMAT` text/json, event names + fields, `run_finished` summaries), verify script retries + "could not check", batched upsert queries, `py.typed` + scripts type-checked.

- **Pay boost + worldwide remote (D-030, 2026-12-17):** `pay_rates` (approximate INR rates set in the private profile — user to verify), pre-score −25/+5/+10 by pay vs minimum, pay shown converted ("$60k-$80k/yr (~52.8-70.4 LPA)") in `show`, `/hunt` JSON and the workbook; `allow_remote_worldwide` → 7 Supabase "Remote, Global/APAC" roles added; Buildin (40 LPA) pre-score 60 → 70.

- **Gmail job alerts via Google API (D-031, 2026-12-17):** `sources/gmail_alerts.py` (read-only OAuth, token per account in `private/google/`), commands `gmail-login`, `gmail-accounts`, `gmail-logout`, `fetch-alerts`; `/hunt` prefers it, Claude connector as fallback; `check-config` shows signed-in accounts. Waiting on the user's Google Cloud OAuth client (README 6b); alert-email parsing to be checked against real alerts on the first run.

- **2026-12-18:** README "Getting started" guide; `score_top_n` 20; application resumes are hard links to the version PDF (no extra space) and versions re-render via temp file + atomic replace so sent resumes never change; a report test made independent of real data.

- **2026-12-18 (D-032):** `job-agent daily` + optional morning schedule (`SCHEDULE_ENABLED` toggle, launchd agent via `schedule sync` / start.sh); real on/off test on this Mac OK; schedule left **off** (user wants manual for now). Test applications 363/344/7 reset.

- **2026-12-18 fresh start (user request):** database and generated data cleared (jobs, scores, applications, runs, raw snapshots, tracker, triage files, generated resumes); setup kept (profile, facts, resumes, companies, Google sign-in, .env). Backup: `private/backups/job_agent-before-fresh-start-2026-12-18.sql.gz`. README updated (Gmail API everywhere, privacy, limitations, fresh-start/restore commands, visa jobs in future scope); `/setup` hand-over covers Gmail sign-in and the schedule toggle.

- **2026-12-18:** `open-tracker` + `OPEN_TRACKER_AFTER_HUNT` (default true): `/hunt` ends by opening the workbook on the Scored sheet; not opened after fetch/daily. Database is empty (fresh start), migrations at head `4b8e1f2a9c3d`.

- **2026-12-18 (D-033):** closed postings — after a fetch, active jobs whose Greenhouse/Lever/Ashby posting is no longer listed on a board that answered with ≥ 1 job are closed (`jobs.closed_at`, migration `f14bbc62148c`, inactive, never deleted; reopened if listed again); search sources are never closed. Summary sheet redesigned as one vertical page; applied / interview / rejected rows coloured green / green / red in Applications and All.

- **2026-12-18 (D-034, after v1):** richer `fill` — native / searchable dropdowns, radio groups, Yes/No buttons, lone yes/no checkboxes; education (school, degree, field, GPA, year), country, "how did you hear" (from the job's earliest sighting), "worked here before" (`worked_here_before` + `past_employers`); demographic questions and consent boxes never touched; unanswered questions saved to `applications/job-<id>/questions.yaml`, Claude-drafted answers approved by the user in `answers.yaml` (hunt skill workflow), cover letter moved to the same per-job folder (old path still read); persistent Chrome profile `private/browser-profile` (0700) for fewer CAPTCHAs, no stealth; per-field retry after React re-renders. Live read-only/fake-facts checks on Greenhouse (InMobi, Zscaler) and Ashby (Tekion): Country, City, School, Location picked from searchable lists; "How did you learn" → "Zscaler Careers Page"; "previously worked for Zscaler" → "No, I have never worked for Zscaler"; Gender/Sex/Pronoun skipped; uploads disabled, nothing submitted. CLI flow checked end to end in a throwaway database against a local form.

- **2026-12-18 (D-035):** `job-agent jobs` (open jobs not applied to: scored first, then pre-score; `--only`, `--json`); *How to apply* column (CLI + To score / Scored / All sheets; `apply/channel.py`); `/apply` skill (guided loop: ready → optional scoring → pick ID → apply → dry-run questions → Claude drafts, user approves → `fill --no-prompt` in background → user submits → `done`); `scripts/jobs.sh` (same loop without Claude; `fill` exit 3 → `apply` + "Submitted?"); opt-in demographic answers (`private/voluntary.yaml`, created with `enabled: false`; example in `config/`). `/update` skill for existing installs after `git pull` (deps + migrations via start.sh, what's new, asks only for new facts/settings, never overwrites private data). It is generic: it finds new settings by comparing `private/*.yaml` / `.env` with `config/*.example.yaml` / `.env.example`; AGENTS.md now requires every new private setting in its example file, enforced by `tests/unit/test_examples.py` (facts, voluntary, .env). `.env.example` gained the optional path settings. **D-036:** `CHANGELOG.md` (New / Changed / Action needed per date; entries for v1 and 2026-12-19); `/update` reads entries since the last pull and walks through Action needed lines; AGENTS.md rules: changelog for user-visible changes, backward-compatible renames. Tested: `jobs` table/JSON, `fill --no-prompt` exits when the tab is closed (closed from outside via CDP in the test), exit 3 on LinkedIn, `done` removes the job from the list, `jobs.sh` with scripted input (invalid entry, more, skip, quit) — all in throwaway databases.

## Checks run (2026-12-18, D-035)
- `ruff check` / `ruff format --check` → clean; `mypy` → no issues
- `pytest` → 326 passed · `-m integration` → 35 passed · `-m browser` → 5 passed; `alembic check` → no drift

## Checks run (2026-12-18, D-034)
- `ruff check` / `ruff format --check` → clean; `mypy` → no issues
- `pytest` → 305 passed · `-m integration` → 34 passed · `-m browser` → 4 passed; `alembic check` → no drift

## Checks run (2026-12-18, end of v1)
- `uv run ruff check .` / `ruff format --check .` → clean; `uv run mypy` (strict, incl. scripts) → no issues
- `uv run pytest` → 271 passed · `-m integration` → 34 passed · `-m browser` → 2 passed
- `alembic upgrade head` / `downgrade -1` / `upgrade head` round trip OK; `alembic check` → no drift
- `job-agent check-config --db` → database ok, Gmail signed in

## Checks run (2026-12-17)
- `uv run ruff check .` → all checks passed
- `uv run ruff format --check .` → clean
- `uv run mypy` (strict) → no issues
- `uv run pytest` → 269 passed (unit; open-tracker)
- `uv run pytest -m browser` → 2 passed (fake Greenhouse/Lever forms filled; never submitted)
- `uv run pytest -m integration` → 32 passed (schema constraints, upsert/dedupe, triage queries, deactivation, apply → done → outcome, report/export)
- `alembic upgrade head` → `downgrade base` → `upgrade head` round-trip OK; `alembic check` → no drift
- `uv run job-agent check-config --db` → database connection ok

## In progress
- Nothing.

## Blockers / needed from user
- Fill the ASK fields in `private/facts.yaml`: current/expected CTC, share current CTC (true/false), portfolio URL. Optional: `private/voluntary.yaml` (off).
- LinkedIn/Naukri job alerts set to daily email (needed by Dec 21).
- Choose report channel (Telegram/email) and hosting (EC2/Railway).

## Known issues
- The Monid API key was pasted into a chat on 2026-12-17: rotate it at app.monid.ai and update `.env`.
- Google Jobs results via Monid: ~40% have no posted date; ~1 call in 20 returns a provider 503 (retried once).
- LinkedIn guest search rate-limits this IP (429) after bursts; daily paced run may or may not get through — Gmail alerts are the reliable LinkedIn path.
- LaTeX compiler does not install on the dev machine → HTML→PDF proposed (D-010).
- Homebrew cannot install packages (outdated Command Line Tools); uv installed via pip into `~/.local/share/uv-venv`, linked at `~/.local/bin/uv` (added to PATH in ~/.zshrc).
- The machine's EnterpriseDB PostgreSQL 17 service was stopped and disabled by the user (2026-12-17); the project DB now uses port 5432. Re-enabling that service would conflict.

## Next step
User commits D-034; then daily use (`./scripts/start.sh` → `/hunt` → `/apply`, or `./scripts/jobs.sh` without Claude). Next feature from `docs/roadmap.md` when the user chooses.
