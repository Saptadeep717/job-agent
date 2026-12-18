# Architecture

> Status: **implemented (v1, 2026-12-18).**

## Pipeline
```
 manual (/hunt) or optional morning schedule (job-agent daily, D-032)
        │
 ① SOURCES → common Job model                                          sources/
    ATS APIs (Greenhouse/Lever/Ashby, parallel, retries+backoff)       ats.py · http.py
    JobSpy: Naukri + Indeed (logged out, paced)                        jobspy_source.py
    Gmail API alert emails (read-only, alert senders only)             gmail_alerts.py
    pasted links (`import`)                                            importer.py
    Monid → Google Jobs (PAID, only `fetch-deep` / /deep-hunt)         monid.py
        ▼
 ② RAW SNAPSHOT   private/raw/<date>/run-N.jsonl.gz (30-day retention)  pipeline/rawstore.py
 ③ RULE FILTERS   location (cities, remote in country, worldwide-open), title keywords and
                  exclusions, max years, stacks — no LLM; rejected.csv  pipeline/filters.py
                  + pay range (any currency, read for kept jobs only)   pipeline/pay.py
 ④ PRE-SCORE      stack coverage, title, dream company, freshness, experience, pay vs minimum
                  (converted with your rates), staffing agencies        pipeline/prescore.py
 ⑤ DEDUPE+SAVE    key = company | title | city (normalised); one job, many sightings;
                  batch upsert; official ATS link preferred             pipeline/normalise.py
                                                                        tracker/repository.py
 ⑥ CLOSE          jobs gone from a complete company board → closed (D-033)
        ▼  (human, in Claude Code)
 ⑦ SCORE          /hunt: rubric → JSON → `save-score` (schema, arithmetic, pay blocker) triage/score.py
        ▼  (human)
 ⑧ APPLY          `apply`: pick main/full-stack resume, hard-link as First_Last_SDE1_Co.pdf,
                  form answers (ASK when unknown)                       apply/prep.py
                  `fill`: Greenhouse/Lever/Ashby in Chrome (own profile): facts, how-did-
                  you-hear, worked-here-before, approved answers, opt-in demographics;
                  never clicks Submit                                   apply/form.py
                  unanswered questions → questions.yaml → Claude drafts → user approves →
                  answers.yaml                                          apply/answers.py
                  `jobs` / `/apply` / scripts/jobs.sh: pick ID → apply → fill → done
                  `done` → Applied + 7-day follow-up; `mark` interview/rejected
 ⑨ TRACK          PostgreSQL → private/output/job-tracker.xlsx (auto-refresh after every
                  data-changing command; /hunt opens it on Scored)       tracker/excel.py
                  report / CSV export                                   tracker/report.py
```

## Key properties
- **Cheap before expensive:** rule filters (no LLM) run before scoring; pay is parsed only for kept jobs.
- **LLM judges, code validates:** scores are schema- and arithmetic-checked; the LLM never writes resumes.
- **Graceful degradation:** a failing source/board is skipped and reported; other steps continue.
  Network calls have timeouts and retry temporary failures with jittered exponential backoff.
- **Nothing is deleted by rules:** rejected postings stay in raw snapshots; low scores, low pay and
  closed postings rank low or hide, never delete.
- **Config-driven candidate:** profile, facts, resumes and companies live in git-ignored `private/`.
- **The human submits:** form filling never clicks Submit (only Yes/No answer buttons); Applied is
  recorded only on confirmation. Demographic questions only from the user's opt-in file.

## Storage
- PostgreSQL: `companies`, `jobs` (incl. pay, `closed_at`), `job_sightings`, `evaluations`,
  `applications` (incl. `prepared_at`), `runs`. Schema only via Alembic migrations.
- Files (git-ignored `private/`): raw snapshots, resume versions and hard-linked application copies,
  the tracker workbook, score JSONs, Google OAuth client + tokens, logs, backups.

## Application status flow
`Discovered → Evaluated (scored) → Resume Tailored (prepared) → Applied → Interview | Rejected`
(`Form Completed` / `Awaiting Approval` exist in the schema but are not used in v1.)
