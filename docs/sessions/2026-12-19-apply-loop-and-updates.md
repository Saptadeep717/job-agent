# Session 2026-12-18/19 — form filling, apply loop, generic updates

## Done
- **D-034** richer `fill`: native / searchable dropdowns, radio groups, Yes/No buttons, lone
  yes/no checkboxes; education, country, "how did you hear" (earliest sighting), "worked here
  before" (`worked_here_before`, `past_employers`); unanswered questions → `questions.yaml`,
  Claude-drafted answers approved by the user → `answers.yaml`; persistent Chrome profile; no
  stealth, CAPTCHAs solved by the user; per-field retry after React re-renders.
- **D-035** `job-agent jobs`, *How to apply* column (CLI + sheets), `/apply` skill,
  `scripts/jobs.sh`, `fill --no-prompt` and exit code 3, opt-in demographic answers
  (`private/voluntary.yaml`).
- **D-036** `/update` skill (generic), `CHANGELOG.md`, AGENTS.md rules (changelog, example files,
  backward-compatible renames), `tests/unit/test_examples.py`, optional path settings in
  `.env.example`.
- Private (not committed): facts split into school / degree / field / GPA, country, worked here
  before = No, past employers (incl. a former company name); `voluntary.yaml` filled and
  enabled by the user.

## Tests run
- ruff, ruff format, mypy (strict): clean.
- pytest: 326 unit · 35 integration · 5 browser; `alembic check`: no drift.
- Live, read-only or with fake facts and uploads disabled, never submitted: Greenhouse (InMobi,
  Zscaler) and Ashby (Tekion) — Country, City, School, Location picked from searchable lists;
  "How did you learn" → "Zscaler Careers Page"; "previously worked for Zscaler" → "No".
- CLI flows in throwaway databases against a local form: `fill --dry-run` / approved answers /
  `--no-prompt` (tab closed from outside), `jobs`, `done`, `jobs.sh` with scripted input.
- One test wrote two snapshot files into the real `private/raw/` (nothing overwritten; removed);
  later tests redirected `RAW_DIR`.

## Open
- User: commit and push; fill current/expected CTC, `share_current_ctc`, portfolio; verify
  `pay_rates`; rotate the Monid key; Gmail re-login weekly.
- Friend: `git pull` → `claude` → `/update`.
- Known gaps: date pickers and multi-select checkboxes are left to the user; some Ashby forms
  list unlabeled checkbox options in `questions.yaml`.
