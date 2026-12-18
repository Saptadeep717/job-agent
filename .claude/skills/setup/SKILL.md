---
name: setup
description: Set up job-agent for a new person on this machine — check prerequisites, start the database, interview the person about their target roles and facts, build their private profile, facts, resume versions and verified company list, then run a first fetch. Use when the user says /setup, "set this up for me / my friend", or the repo has no private/profile.yaml yet.
---

# /setup — set up job-agent for a new person

You are setting this tool up for the person in front of you (the "candidate"). Work in phases,
report progress briefly after each, and stop to ask whenever something needs their decision.
Run commands from the repo root. uv may be at `~/.local/bin/uv` if `uv` isn't on PATH.

**Ground rules**
- Never invent anything about the candidate: skills, numbers, dates, employers, links. If you don't
  know, ask; if they don't know, leave it empty (it shows as ASK later).
- Everything personal goes only into `private/` (git-ignored). Never write personal data into
  tracked files, commits or logs.
- If `private/` already has files, show what exists and ask before overwriting anything.
- Never submit applications or log in to job sites.

## Phase 1 — machine check
Run and report:
```
git --version; docker --version; docker info >/dev/null 2>&1 && echo docker-running
uv --version || ~/.local/bin/uv --version
ls "/Applications/Google Chrome.app" 2>/dev/null || command -v google-chrome
```
- **uv missing** → install it (`curl -LsSf https://astral.sh/uv/install.sh | sh`; if that's not
  possible, the venv method in README "Prerequisites").
- **Docker or Chrome missing** → the candidate must install them (GUI installers need their
  password). Give the links from the README and wait; don't continue without Docker.
- Linux: Chrome path is usually `/usr/bin/google-chrome` → put `CHROME_PATH=` in `.env`.

## Phase 2 — project bootstrap
```
cp -n .env.example .env
mkdir -p private/resumes
./scripts/start.sh          # starts Docker + database, uv sync, migrations, check-config
uv run pytest -q            # unit tests should pass
```
If port 5432 is taken, follow README "Database with Docker" (stop the other service or use 5433
in both `docker-compose.yml` and `.env`). `check-config` will report the missing profile — that
is expected at this point.

## Phase 3 — interview (one topic at a time, short questions)
Explain first: "I'll ask a few questions to set this up for you. You can skip any of them."
Ask in this order; confirm your understanding in one line after each answer.

1. **Identity**: full name, email, phone, city, LinkedIn / GitHub / portfolio links.
2. **Target roles**: what roles, in their words (e.g. "backend engineer", "data scientist").
   Then propose `title_keywords` and `exclude_title_words` and let them adjust.
3. **Where**: country, cities (you add common aliases, e.g. Bangalore → Bengaluru), remote OK?
4. **Level**: their experience, the maximum years a job may require, and the minimum yearly pay
   they would accept, written like a job post → `targets.min_pay` (e.g. `"10 LPA"`,
   `"$120k a year"`, `"€60,000 per year"`; skip = no pay rule). Jobs stating lower pay are ranked
   low, never removed; well-paid ones get a small boost. If they'd consider jobs paid in other
   currencies, add `pay_rates` (ask them to confirm today's rates; never guess them silently).
3b. **Remote abroad**: would they take a remote job with a foreign company open worldwide?
   Yes → `allow_remote_worldwide: true` (roles tied to another country stay out).
5. **Skills / stacks**: what they work with (→ `target_stacks`), what they don't want as a main
   stack (→ `skip_stacks`). Propose `prescore.stack_families` (interchangeable stacks grouped,
   e.g. `python: [python, django, fastapi]`).
6. **Role fit**: propose a `triage.role_fit` table for their field (4–6 kinds of role, 0–20
   points, best fit 20), e.g. backend: backend 20 · full-stack 16 · platform 14 …;
   data science: applied ML 20 · ML engineering 18 · analytics 14 …. Let them adjust.
7. **Dream companies** (→ `priority_companies`) and companies to never show.
8. **Resume**: ask for their resume file (PDF, DOCX or LaTeX/text). Ask whether one version is
   enough or they want variants for different role types (e.g. ML vs analytics) and which
   keywords should pick each variant.
9. **Form facts** (all optional): current company and title, career start month (YYYY-MM),
   country, education (school, degree, field of study, GPA, graduation year), notice period,
   current and expected pay, whether forms may see current pay, relocation, work authorization,
   "have you worked here before?" (usual answer) and past employers. Mention that optional
   demographic questions (gender etc.) are left to them unless they opt in via
   `private/voluntary.yaml` (copy of `config/voluntary.example.yaml`, `enabled: true`); never
   ask for these answers yourself.
10. **Notes for scoring** (optional): skills they know only at a basic level, work that should
    count in a particular way → `private/triage_notes.md`.

## Phase 4 — write the private config
- `private/profile.yaml` from `config/profile.example.yaml` (or
  `config/profile.example.data-scientist.yaml` for data roles), filled with their answers:
  candidate, targets (incl. `country`, `allow_remote`, `priority_companies`), resumes, triage
  (incl. `role_fit`), prescore (`strong_title_keywords`, `stack_families`), jobspy
  (`search_terms` from their target roles; sites `[indeed]`, plus `naukri` for India; LinkedIn
  comes through alert emails instead).
- `private/facts.yaml` from `config/facts.example.yaml`.
- `private/triage_notes.md` if they gave notes.
- Validate: `uv run job-agent check-config` — fix anything it reports as failed.

## Phase 5 — resume versions (needs their approval)
1. Read their resume file. For DOCX, ask for a PDF export if you can't read it.
2. Start from `config/resume.template.html`. Fill it with their real content only: same
   employers, dates, numbers and technologies. You may reorder sections and bullets and tighten
   wording; never add claims. For variants, change emphasis/order only.
3. Save as `private/resumes/<version>.html` and check each:
   ```
   uv run python scripts/render_resume.py private/resumes/<version>.html private/output/versions/<version>.pdf --name "<Full Name>"
   uv run python scripts/wrap_report.py private/resumes/<version>.html   # if it overflows one page
   ```
4. Show them each PDF (path) and a list of every wording change. Apply their edits. Continue only
   after they approve each version.

## Phase 6 — company list
1. Propose 40–100 candidate companies for their field and country (product companies, strong
   startups, their dream list). Show the list; let them add/remove.
2. Write `private/company_candidates.txt` (`Name` or `Name | slug1, slug2` per line), then:
   ```
   uv run python scripts/verify_ats_boards.py private/company_candidates.txt private/companies.yaml
   ```
3. Show verified boards with region job counts and the unverified list. Flag matches that may be
   a different company with the same slug (short/common names, 0 jobs, unexpected locations)
   and remove any they reject. Unverified companies still arrive through job sites and alerts.

## Phase 7 — first run
```
uv run job-agent check-config --db     # everything should be ok (optional items may say optional)
uv run job-agent fetch                 # ~1–3 min
uv run job-agent pending --limit 10
```
Show the counts (fetched / passed / rejected) and the top 10. If good roles were rejected, open
`private/raw/<date>/run-*-rejected.csv`, adjust `profile.yaml`, run `uv run job-agent refilter --days 1`.

## Phase 8 — hand-over
Tell them, briefly:
- **Every time**: `./scripts/start.sh`, then `claude` and `/hunt`.
- **Applying**: `job-agent apply <id>` / `fill <id>`, submit yourself, then `done <id>`.
- **Tracker**: `private/output/job-tracker.xlsx` updates itself after every change (open in
  Numbers/Excel/Google Sheets; in VS Code via the *Excel Viewer* extension).
- **Set up job alerts** on LinkedIn (and Naukri in India) (daily email), then connect Gmail once
  (read-only, alert senders only): README section 6b — Google Cloud project → enable Gmail API →
  OAuth consent screen (External, add their Gmail as a **test user**) → Desktop-app credential saved
  as `private/google/credentials.json` → `uv run job-agent gmail-login`. Re-run `gmail-login` when
  Google expires the sign-in (every 7 days in Testing mode).
- **Optional morning run**: `SCHEDULE_ENABLED=true` and `SCHEDULE_TIME=08:30` in `.env`, then
  `./scripts/start.sh` → jobs and alerts are fetched every morning; they still run `/hunt` to score.
- **Fill remaining ASK facts** in `private/facts.yaml` when they know them.
- **Optional, paid:** more jobs via Google Jobs with a Monid key (`MONID_API_KEY` in `.env`, README
  "Monid"); then `/deep-hunt` when they want it. Never set it up without asking.
- Their data stays in `private/`; nothing personal is committed.
