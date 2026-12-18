# Overview

> Status: **v1 implemented (2026-12-18).** Planned items are marked as such.

## Purpose
A personal job-search agent: it discovers newly posted jobs, filters them with plain rules, ranks
them, has Claude Code score the best ones against the candidate's real resume, prepares each
application (the right pre-made resume, form answers, automatic form filling on
Greenhouse/Lever/Ashby) and tracks everything — while the human makes every submission. It is also
a portfolio project, so the engine is role- and country-agnostic: all candidate specifics live in
git-ignored `private/` config (D-024).

## Users
Single candidate per repo copy. Multi-user is out of scope (each person runs their own copy).

## Scope (v1, implemented)
- Sources: Greenhouse / Lever / Ashby public APIs for a verified company list; JobSpy (logged out)
  for Naukri + Indeed; LinkedIn/Naukri alert emails via the Gmail API (read-only, D-031); links the
  user pastes; optional paid Google Jobs via Monid (`/deep-hunt`, D-025).
- Raw snapshots, rule filters (no LLM, D-015), dedupe across sources, pre-score (stack, title,
  dream company, freshness, experience, pay vs minimum, staffing agencies), closed postings (D-033).
- Scoring in Claude Code (`/hunt`) with a fixed, code-validated rubric (D-021, pay blocker D-027).
- Two pre-made, approved resumes (main, full-stack) picked per job (D-018); no per-job tailoring.
- `apply` / `fill` (never submits, D-006, D-023) / `done` / `mark`; `fill` handles dropdowns,
  radio and Yes/No buttons, education, "how did you hear", company questions drafted by Claude and
  approved by the user, opt-in demographic answers (D-034, D-035); the `/apply` loop and
  `scripts/jobs.sh` (pick a job ID → apply → done); `jobs` list with *How to apply*; PostgreSQL
  tracker; one auto-refreshed Excel workbook; reports and CSV export.
- Updates for existing installs: `git pull` → `/update`, driven by `CHANGELOG.md` and the example
  files (D-036).
- `job-agent daily` + optional morning schedule toggle (D-032).

**Out:** auto-submission, LinkedIn Easy Apply / Naukri apply automation, logging in to job sites,
per-job resume rewriting, multi-user hosting.

## Tech stack
| Area | Choice |
|---|---|
| Language / tooling | Python 3.12, uv, ruff, mypy (strict), pytest; GitHub Actions CI (unit + PostgreSQL integration) |
| Interface | Typer CLI (+ rich tables); Claude Code skills `/setup`, `/hunt`, `/apply`, `/update`, `/deep-hunt`; `scripts/jobs.sh` |
| Database | PostgreSQL 16 in Docker; SQLAlchemy 2 + Alembic migrations |
| HTTP | httpx with timeouts and retries with jittered exponential backoff (D-029) |
| Job sources | public ATS APIs, python-jobspy, Gmail API (google-auth-oauthlib), Monid (optional) |
| LLM | none in the automated path; scoring in Claude Code |
| Resume rendering | HTML → PDF via installed Chrome (Playwright); one-page + parse checks |
| Form filling | Playwright, installed Chrome with its own persistent profile, label-based; text, dropdowns, radio, Yes/No buttons; never clicks Submit, no stealth / CAPTCHA solving |
| Tracker view | openpyxl workbook (`private/output/job-tracker.xlsx`) + CSV |
| Logging | structured logfmt / JSON lines to stderr |
| Scheduling | optional macOS launchd agent for `job-agent daily` (toggle in `.env`) |
| API / hosting | none (local CLI); a FastAPI dashboard is future scope |

## Target profile (non-sensitive summary; details in `private/`)
Backend, full-stack (backend-heavy) and AI engineer roles; Python, Node.js/TypeScript, Go; Indian
cities plus remote (India, and roles open worldwide); up to 3 years required.
