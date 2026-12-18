# job-agent — agent instructions

General rules: `~/.claude/AGENTS.md` (user level, incl. the production quality bar). This file adds project-specific rules only.

## Read first
1. `project-context/overview.md` — what this is and its scope
2. `project-context/decisions.md` — accepted decisions (do not contradict them without discussion)
3. `docs/status.md` — current state and next step
4. `project-context/architecture.md` — when touching pipeline structure

## Project rules (hard constraints)
- **Public repo.** Nothing from `private/` (candidate facts, bullet bank, resumes, tracker data) may be committed, logged, or copied into docs. `.env` holds secrets; `.env.example` holds key names only.
- **Never log in to LinkedIn or Naukri** from code, and never automate their apply flows (LinkedIn Easy Apply, Naukri apply). Discovery is logged-out only, at low volume, with no proxies or anti-detection tricks. See D-003.
- **Never submit an application.** Form automation must stop before the final Submit/Apply/Confirm. A job is marked `Applied` only after the user confirms submission. See D-006.
- **No fabrication in resumes.** Resumes are pre-made, user-approved versions in `private/resumes/` (main, full-stack); code only picks one and copies it as `{First}_{Last}_SDE1_{Company}.pdf`. Never change resume content without the user — technologies, employers, dates and numbers are never altered. See D-007, D-018.
- **Respect rate limits and terms.** Every external call has a timeout; scraping sources degrade gracefully (skip the source for the day) instead of retrying aggressively.
- **Unknown candidate facts → ask**, never guess (CTC, notice period, legal declarations).
- **Changelog for user-visible changes.** Any change a user notices (new command/skill/setting, changed behaviour, manual step) gets a line in `CHANGELOG.md` under today's date — **New**, **Changed**, **Action needed** (write "none" if nothing). Manual steps that aren't settings (sign in again, new API key, new app to install) must be an Action needed line: `/update` walks users through them.
- **Renamed or reshaped settings stay backward compatible.** Keep accepting the old name/shape (as `min_pay_lpa` still is) and add an Action needed line describing the move; never break an existing user's `private/` files or `.env` on pull.
- **Every new private setting goes in its example file too.** A new key in `private/*.yaml` must be added (with a comment) to the matching `config/*.example.yaml`, a new private file needs a new `config/<name>.example.yaml`, and a new env setting goes in `.env.example`. The `/update` skill finds what's new for existing users by comparing these files.

## Commands
uv is installed at `~/.local/bin/uv` (add `~/.local/bin` to PATH, or use the full path).
- start (any day): `./scripts/start.sh` · first-time setup for a new person: the `/setup` skill · after `git pull` on an existing install: the `/update` skill
- setup (manual): `cp .env.example .env` · `docker compose up -d db` · `uv sync`
- migrate: `uv run alembic upgrade head` · new migration: `uv run alembic revision --autogenerate -m "<msg>"`
- run: `uv run job-agent --help` (currently: `version`, `check-config [--db]`, `fetch [--sources ats,jobspy] [--company X] [--dry-run] [--if-stale H]`, `refilter --days N`, `pending [--json]`, `save-score <id> --file F`, `show <id>`, `gaps --days N`, `apply <id>`, `done <id>`, `skip <id>`, `mark <id> interview|rejected`, `jobs [--only all|scored|unscored] [--json]` (open jobs not applied to, scored first — D-035), `tracker`, `import [urls] [--file] [--source alert|manual]`, `fill <id> [--dry-run] [--no-prompt]` (exit 3 = not an ATS form; `--no-prompt` waits for the form tab to close, for /apply; demographic answers only from opt-in `private/voluntary.yaml`; also saves unanswered questions to `private/output/applications/job-<id>/questions.yaml`; approved answers in `answers.yaml` — D-034), `report [--hours N]`, `export [-o path] [--open] [--csv]` (refreshes `private/output/job-tracker.xlsx`, which also auto-refreshes after every data-changing command), `fetch-deep [--dry-run] [--force] [--if-stale H]` (PAID; skips within 12 h unless `--force`, only when the user asks — D-025), `rekey`, `show <id> --json`, `daily [--scheduled]`, `schedule [status|sync]`, `gmail-login`, `gmail-accounts`, `fetch-alerts`)
- morning routine: the `/hunt` project skill (`.claude/skills/hunt/SKILL.md`)
- apply loop: the `/apply` skill (`.claude/skills/apply/SKILL.md`); without Claude: `./scripts/jobs.sh`
- paid extra source, only on request: the `/deep-hunt` skill (`.claude/skills/deep-hunt/SKILL.md`); never run Monid from `/hunt` or on your own
- scripts: `scripts/verify_ats_boards.py` (find/verify company ATS boards), `scripts/render_resume.py` (render + check a resume PDF), `scripts/wrap_report.py` (find short wrapped lines)
- lint/format/types: `uv run ruff check .` · `uv run ruff format .` · `uv run mypy`
- tests: `uv run pytest` (unit; integration excluded by default) · `uv run pytest -m integration` (needs DB)
