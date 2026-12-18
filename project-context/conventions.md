# Conventions

> Status: **proposed** — confirm/adjust when the scaffold is created. Production quality bar: `~/.claude/AGENTS.md` §5.

## Structure (planned)
```
src/job_agent/
  sources/      one module per source; each returns list[Job]
  pipeline/     normalise, dedupe, enrich, filters, score, variant, tailor, validate, render
  apply/        playwright handlers (greenhouse, lever, ashby, generic) + workday adapter
  tracker/      db models, repositories, sheets sync
  report/
  config.py     settings loaded + validated at startup
  cli.py        Typer entry point (run, apply <id>, done <id>, skip <id>)
templates/      resume HTML template(s)
migrations/     Alembic
tests/          unit/ and integration/ (fixtures, no live paid APIs)
private/        git-ignored candidate data and outputs
```

## Code
- Type hints everywhere; Pydantic models for config, Job, and all LLM outputs (schema-validated).
- Each source/handler behind a small interface so implementations can be swapped (e.g. reused Workday tool).
- Timeouts on every network call; retries only for idempotent operations with backoff.
- Structured logging; never log secrets or candidate personal data.

## Tooling (accepted 2026-12-17, see D-014)
- uv for Python 3.12, dependencies and `uv.lock` (commit the lock file).
- ruff (lint + format, line length 100), mypy `--strict` with the pydantic plugin, pytest.
- Tests marked `integration` (DB/network) are excluded from default runs.
- CI: `.github/workflows/ci.yml` runs ruff, format check, mypy and unit tests on push.

## Changes users will notice (D-036)
- Add a `CHANGELOG.md` entry under today's date: **New**, **Changed**, **Action needed** ("none").
- New private setting → also in the matching `config/*.example.yaml` (new file → new example;
  env setting → `.env.example`); `tests/unit/test_examples.py` checks facts, voluntary and `.env`.
- Renamed or reshaped settings keep accepting the old form, plus an Action needed line.

## Git
- Small, focused commits with descriptive messages. No commits without user approval (per general rules).
- Never commit `private/`, `.env`, generated PDFs, or tracker exports.
