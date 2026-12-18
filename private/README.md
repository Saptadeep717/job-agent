# private/ (git-ignored)

Personal and sensitive data. Never commit, log, or copy into docs. Everything here except this
README is ignored by git.

Typical contents (created by `/setup` or by hand from `config/*.example.*`):
- `profile.yaml` — targets, cities, stacks, minimum pay, resume versions (with your real name)
- `facts.yaml` — form answers: contact details, CTC, notice period, links
- `voluntary.yaml` — optional demographic answers for forms; off until `enabled: true`
- `browser-profile/` — `fill`'s own Chrome profile (cookies of sites opened in it)
- `triage_notes.md` — optional notes for `/hunt` scoring
- `resumes/*.html` — your resume versions
- `companies.yaml`, `company_candidates.txt` — verified company job boards
- `google/` — Gmail OAuth client (`credentials.json`) and sign-in tokens (owner-only files)
- `raw/` — fetched job snapshots (30 days) · `triage/` — score files · `output/` — resume PDFs,
  `job-tracker.xlsx` · `logs/` · `reports/` · `backups/` — database dumps
