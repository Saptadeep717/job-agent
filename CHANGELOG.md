# Changelog

What changed for people who use job-agent, newest first. After `git pull`, run `/update` in
Claude Code: it reads the entries since your last pull and walks you through every
**Action needed** line. Without Claude, read the new entries yourself and run
`./scripts/start.sh`.

Each entry: **New** (what you can do now), **Changed** (what works differently), **Action
needed** (anything you must do by hand — or "none").

## 2026-12-19
**New**
- `/apply` in Claude Code: one list of open jobs (scored first, then by pre-score), type a job
  ID, Claude prepares the resume, drafts answers to company questions for your approval and
  fills the form; you submit and say `done`.
- `./scripts/jobs.sh`: the same apply loop in the terminal, without Claude.
- `job-agent jobs`: open jobs you haven't applied to, with a *How to apply* label; the same
  column is in the tracker's *To score*, *Scored* and *All* sheets — apply without scoring.
- `fill` handles dropdowns, searchable dropdowns, radio and Yes/No buttons; answers education,
  country, "How did you hear about this job?" (from where the job was found) and "Have you
  worked here before?".
- Company questions ("Why us?"): `fill <id> --dry-run` saves them; Claude drafts answers, you
  approve them (`private/output/applications/job-<id>/answers.yaml`), `fill` uses them.
- Optional demographic answers (gender, race, veteran, disability…): `private/voluntary.yaml`,
  off unless you set `enabled: true`.
- `fill` keeps its own Chrome profile (`private/browser-profile/`): fewer CAPTCHAs.
- `/update` in Claude Code: brings your install up to date after `git pull`.

**Changed**
- Cover letters are read from `private/output/applications/job-<id>/cover_letter.txt` (the old
  location still works).
- `fill` exits with code 3 when a link isn't a Greenhouse/Lever/Ashby form.

**Action needed**
- Optional: add the new facts to `private/facts.yaml` — `country`, `school`, `field_of_study`,
  `gpa`, `worked_here_before`, `past_employers` (`/update` asks for them). An old one-line
  `degree` keeps working.
- Optional: copy `config/voluntary.example.yaml` to `private/voluntary.yaml` if you want
  demographic questions answered.

## 2026-12-18 — v1
**New**
- The full pipeline: company boards (Greenhouse, Lever, Ashby), Naukri and Indeed, LinkedIn and
  Naukri alert emails via Gmail (read-only), optional paid Google Jobs (`/deep-hunt`); rule
  filters, pre-score, `/hunt` scoring in Claude Code; `apply`, `fill`, `done`; the Excel
  tracker; the optional morning schedule; closed postings.

**Action needed**
- First-time setup: README → Getting started (or `/setup` in Claude Code).
