<div align="center">

# 🧭 job-agent

**A personal job-search pipeline that finds the right roles, ranks them honestly, and prepares
every application — while you stay in control of every submission.**

Python 3.12 · PostgreSQL · Playwright · Claude Code · uv · Docker · Excel tracker · MIT

*Role-agnostic and country-agnostic: a backend engineer, a data scientist or anyone else uses the
same engine with a different profile.*

</div>

---

## Table of contents
0. [**Getting started (new here? read this first)**](#-getting-started)
1. [What it does](#-what-it-does)
2. [Design principles](#-design-principles)
3. [How it works](#-how-it-works)
4. [Quick start](#-quick-start) · [Guided setup with Claude (`/setup`)](#-guided-setup-with-claude-setup)
5. [Full setup on a new laptop](#-full-setup-on-a-new-laptop) · [Starting it again any day](#-starting-it-again-any-day)
6. [Make it yours: what to change](#-make-it-yours-what-to-change)
   · [Use it for any role (data scientist example)](#-use-it-for-any-role-eg-data-scientist)
7. [Daily usage](#-daily-usage) · [Your job tracker (Excel)](#-your-job-tracker-excel)
8. [Command reference](#-command-reference)
9. [Data: what is stored where](#-data-what-is-stored-where)
10. [Testing and quality](#-testing-and-quality)
11. [Troubleshooting](#-troubleshooting)
12. [Privacy and safety](#-privacy-and-safety)
13. [Limitations](#-limitations)
14. [Future scope](#-future-scope)
15. [Project structure](#-project-structure)
16. [Credits](#-credits)

---

## 🏁 Getting started

A step-by-step path for someone who has never seen this project. About 30–45 minutes the first
time, then ~10 minutes a day.

**What it is:** a personal job-search assistant. It finds jobs (company job boards,
Naukri/Indeed, your LinkedIn alert emails), filters them to your cities, roles, experience and
stack, scores them against your real resume in Claude Code, prepares each application (the right
resume, form answers, automatic form filling on Greenhouse/Lever/Ashby) and tracks everything in
one Excel file. **It never submits an application for you.**

**Step 1 — install the tools (once)**

| Tool | Why | Get it |
|---|---|---|
| Git | download the project | macOS: `xcode-select --install` |
| Docker Desktop | runs the database | [docker.com](https://www.docker.com/products/docker-desktop/) |
| Google Chrome | resume PDFs + form filling | [google.com/chrome](https://www.google.com/chrome/) |
| uv | Python + dependencies | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Claude Code | scoring + guided setup | [claude.com/claude-code](https://claude.com/claude-code) |

**Step 2 — get the project**
```sh
git clone <repo-url> job-agent && cd job-agent
```

**Step 3 — let Claude set it up (recommended)**
```sh
claude            # then type:  /setup
```
`/setup` checks your machine, starts the database, asks about you (target roles, cities,
experience, stacks, minimum pay, dream companies), builds your private profile and form answers,
turns your resume into one-page versions (you approve each), finds and verifies company job boards
for your field, and runs a first search. Everything personal stays in `private/` — never
committed. (Manual alternative: [Quick start](#-quick-start).)

**Step 4 — LinkedIn alerts through Gmail (optional, recommended)**
1. On LinkedIn: search your role + city → **Set alert → daily → email**.
2. One-time Google setup ([Gmail job alerts](#6b-gmail-job-alerts-read-only-without-claudes-connector)):
   Google Cloud project → enable **Gmail API** → OAuth consent screen (**External**, add yourself
   as a **test user**) → **Desktop app** credential saved as `private/google/credentials.json`.
3. `uv run job-agent gmail-login` and sign in (read-only; Google asks again every 7 days).

**Step 5 — your daily routine (~10 minutes)**
```sh
cd job-agent
./scripts/start.sh        # starts Docker + database, checks everything
claude                    # then:  /hunt
```
`/hunt` fetches new jobs, reads your alert emails, **scores the best 20** against your resume and
shows a ranked table with the top 5 and their apply links (`/hunt 30` to score more), then opens
the tracker on the **Scored** sheet (turn off with `OPEN_TRACKER_AFTER_HUNT=false`).

**Optional — run it every morning automatically.** In `.env` set `SCHEDULE_ENABLED=true` and
`SCHEDULE_TIME=08:30`, then run `./scripts/start.sh` (or `uv run job-agent schedule sync`). Each
morning `job-agent daily` fetches jobs and alert emails and refreshes the tracker (macOS; runs on
wake if the Mac was asleep). Scoring stays with you (`/hunt`). Set it back to `false` + sync to
turn it off. `uv run job-agent schedule` shows the current state; logs: `private/logs/daily.log`.

**Step 6 — apply: the easy way (one command)**

| With Claude | Without Claude |
|---|---|
| `claude`, then **`/apply`** (or paste: *run the job-agent apply loop*) | **`./scripts/jobs.sh`** |
| gets jobs ready, offers to score new ones, shows one numbered list, drafts answers to company questions for your approval, opens and fills the form | gets jobs ready, shows the same list, fills forms / opens links; company questions are left to you |

Both show **every open job you haven't applied to** — Claude-scored ones first, then the rest by
pre-score, so you can apply **without scoring**. Type a **job ID** (it never changes), review the
form in Chrome, click Submit yourself, then say **`done`** (or answer *"Submitted? y"*). The
*How to apply* column says which are quick: **"Form — fill works"** (Greenhouse/Lever/Ashby) or
**manual** (LinkedIn, Naukri, job and company sites). Terminal list any time:
`uv run job-agent jobs [--only scored|unscored]`.

**Step 6b — or apply step by step**
```sh
uv run job-agent apply <id>   # picks your resume, names it for the company, shows answers, opens the link
uv run job-agent fill <id>    # Greenhouse / Lever / Ashby: fills the form in Chrome
```
**You** review and click Submit (LinkedIn/Naukri: apply on the site with the prepared resume).
Then `uv run job-agent done <id>` — marked applied, follow-up reminder in 7 days. Later:
`uv run job-agent mark <id> interview` (or `rejected`).

**Step 7 — track everything:** open **`private/output/job-tracker.xlsx`** (it updates itself):
*By day* (found / scored / prepared / applied per day), *Applications* (each application with
dates and follow-ups due), *Scored* / *To score* (ranked jobs with links). Excel, Numbers, Google
Sheets, or VS Code with the *Excel Viewer* extension. Terminal: `uv run job-agent tracker`.

**Step 8 — stop and come back any time:** `docker compose stop db` keeps your data;
`./scripts/start.sh` + `/hunt` to continue.

**Step 9 — get updates:** `git pull`, then `claude` → **`/update`**. It installs new
dependencies and database changes, explains what's new from [`CHANGELOG.md`](CHANGELOG.md),
walks you through any **Action needed** step, and asks only for new facts or settings you haven't
filled in. Your `private/` files and `.env` are never overwritten (git ignores them). Keep your
personal changes in `private/` (and `.env`): editing the shared code or docs can make a pull
conflict. Without Claude: `git pull && ./scripts/start.sh`, then read the new
`CHANGELOG.md` entries and compare `private/*.yaml` with `config/*.example.yaml`.

**Extras:** `/deep-hunt` searches Google Jobs via Monid for more jobs (paid, ~$0.003 a run;
needs `MONID_API_KEY`) · `uv run job-agent gaps` shows your most-missing skills.
**Something wrong?** `uv run job-agent check-config --db`, then [Troubleshooting](#-troubleshooting).

---

## ✨ What it does

| Stage | What happens | Who does it |
|---|---|---|
| **Discover** | Pulls new postings from ~85 company job boards (Greenhouse, Lever, Ashby) and from Naukri + Indeed | code |
| **Discover more** *(optional, paid)* | Searches Google Jobs through [Monid](https://monid.ai) — LinkedIn, Instahyre, Cutshort, Wellfound, career pages — only when you run it, about $0.003 a run | code, on request |
| **Snapshot** | Saves *everything* fetched, untouched, so nothing is ever silently lost | code |
| **Filter** | Drops wrong city, wrong title, too senior, wrong primary stack — and writes down why | code |
| **Rank** | Gives each remaining job a 0–100 pre-score (stack coverage, title, dream company, freshness, experience) | code |
| **Alerts** | Reads your LinkedIn / Naukri job-alert emails (Gmail API, read-only, alert senders only) and imports those jobs | code (after your one-time Google sign-in) |
| **Score** | Reads the full job description against your real resume and scores it with a fixed rubric | Claude Code, validated by code |
| **Prepare** | Picks the right resume version, copies it as `First_Last_SDE1_<Company>.pdf`, shows your form answers | code |
| **Fill** | Opens the application form in Chrome, fills standard fields, uploads the resume | code |
| **Submit** | Reviews and clicks Submit | **you — always** |
| **Track** | Applied date, confirmation id, follow-up reminders, outcomes, reports, and **one Excel workbook that updates itself** after every change | code |

---

## 🧱 Design principles

- **It never submits.** The form filler has no "click" step at all. An application is recorded as
  *applied* only after you confirm you submitted it.
- **It never invents.** Resumes are pre-made versions you approved; the code only chooses one.
  Scores and form answers come only from your real facts. Anything unknown is shown as `ASK`.
- **It plays fair with job sites.** Official public APIs first. Job sites only logged-out and
  low-volume. On a rate limit, that source is skipped for the day — no proxies, no evasion, never
  logging in to LinkedIn or Naukri. LinkedIn coverage comes from *your own* alert emails.
- **Rules before models.** Fetching, filtering, ranking, dedupe and validation are deterministic
  code. The language model is used only for judgment (scoring, cover letters), and its output is
  schema-checked before it is saved.
- **Polite, resilient network calls.** Every request has a timeout. Temporary failures (timeouts,
  HTTP 429 and 5xx) are retried up to 3 times with exponential backoff and jitter, honouring a
  server's `Retry-After`; other errors are not retried. Company boards are fetched 8 at a time,
  and one failing source never stops the run. LinkedIn is never retried after a 429 (D-003).
- **Structured logs.** Logs go to stderr as `key=value` lines (or JSON with `LOG_FORMAT=json`):
  a fixed event name plus fields, e.g. `event=http_retry url=… attempt=1 wait_s=0.7 reason="HTTP 503"`,
  and one `event=run_finished` summary per run. No secrets or personal data are logged;
  command output for you goes to stdout.
- **Auditable by default.** Every run keeps a raw snapshot and a `rejected.csv` with the reason
  each posting was dropped. Changed a rule? Re-apply it to old snapshots without refetching.
- **Nothing personal in git.** Profile, facts, resumes, company list and all outputs live in a
  git-ignored `private/` folder.

---

## ⚙️ How it works

### The big picture

```mermaid
flowchart TD
    subgraph Sources
        A[Greenhouse / Lever / Ashby<br/>public job-board APIs]
        B[Naukri + Indeed<br/>via JobSpy, logged out]
        C[LinkedIn / Naukri alert emails<br/>Gmail API, read-only: fetch-alerts]
        D[Links you paste<br/>job-agent import]
        E[Google Jobs via Monid<br/>optional, paid, on request]
    end

    A --> F[fetch]
    B --> F
    C --> I[import]
    D --> I
    E --> M[fetch-deep / /deep-hunt]

    F --> R[(Raw snapshot<br/>private/raw/*.jsonl.gz)]
    I --> R
    M --> R
    R --> FL{Rule filters<br/>location · title · experience · stack}
    FL -- rejected --> RJ[rejected.csv<br/>with reasons]
    FL -- passed --> PS[Pre-score 0–100]
    PS --> DB[(PostgreSQL<br/>deduplicated jobs)]

    DB --> T[/hunt in Claude Code<br/>score vs real resume/]
    T --> SV[save-score<br/>schema + arithmetic checked]
    SV --> DB

    DB --> AP[apply<br/>resume copy + answers]
    AP --> FI[fill<br/>Chrome form filling]
    FI --> U((You review<br/>and submit))
    U --> DN[done<br/>applied + follow-up]
    DN --> DB
    DB --> RP[tracker · report]
    DB --> XL[[job-tracker.xlsx<br/>refreshed after every change]]
```

### Stage by stage

**1. Discovery — `job-agent fetch`**
- **Company boards**: every verified company's public Greenhouse / Lever / Ashby board is read in
  full (these list all open roles, so a skipped day loses nothing).
- **Job sites**: JobSpy searches Naukri and Indeed for your search terms, looking back to your last
  successful fetch (24 hours minimum, 7 days maximum).
- Each source fails independently: one broken board or a blocked site never stops the run.
- `--if-stale 12` makes it skip entirely if a fetch succeeded in the last 12 hours.

**1b. Optional, paid discovery — `job-agent fetch-deep` / `/deep-hunt`** (see [Monid](#7-deep-hunt-optional-paid--more-jobs-from-google-jobs-via-monid))
- Searches Google Jobs for your search terms and city through Monid. Runs **only when you ask**;
  `fetch` and `/hunt` never call it. Skips (no charge) if it already ran in the last 12 hours.
- Its jobs follow exactly the same path below: snapshot → filters → dedupe → pre-score.
- The apply link is kept only when it is the company's own form or careers site; otherwise you
  get the listing (LinkedIn, Instahyre…) and apply there yourself.

**2. Raw landing zone**
- Everything fetched is written to `private/raw/<date>/run-<id>.jsonl.gz` (JSON Lines, gzipped,
  ~6–8 MB/day). Kept for 30 days, then pruned automatically.

**3. Rule filters** (no AI) — each rejected posting goes to `run-<id>-rejected.csv` with its reason:

| Filter | Rule |
|---|---|
| Location | one of your cities (with aliases, e.g. Bangalore → Bengaluru) or remote in your `country`; with `allow_remote_worldwide`, also remote roles open worldwide or in your region ("Remote, Global", "Remote, APAC", "work from anywhere") — never ones tied to another country ("Remote – US", "must be based in the US", "authorized to work in the United States") |
| Title | must contain a target keyword; excluded words (senior, lead, intern…) are checked *outside* the matched phrase, so "Member of Technical Staff" passes but "Staff Engineer" doesn't |
| Experience | minimum years parsed from the text ("2–4 years", "3+ yrs", "fresher"); too many → rejected |
| Pay | never a reason to reject; the stated range is read (INR, USD, EUR, GBP, CAD, AUD, SGD, AED, CHF; per year/month/hour) and used by the pay rule |
| Stack | rejected only if the *title* is a non-target stack ("Java Developer") or the description mentions only non-target stacks. JavaScript ≠ Java; "go fast" ≠ Go |

**4. Pre-score** (no AI, 0–100) used to rank what you look at first:

| Part | Points |
|---|---|
| Stack coverage — your stack families (`prescore.stack_families`) ÷ all stack families mentioned | 30 |
| Title fit — full points for your `prescore.strong_title_keywords`, 15 for other target titles | 25 |
| Dream company (your priority list) | 20 |
| Freshness (posted ≤1 day 15 · ≤3 days 10 · ≤7 days 5) | 15 |
| Experience fit | 10 |
| Staffing / recruitment agency | −25 |
| Stated pay vs your `min_pay` (midpoint; other currencies converted with your `pay_rates`): below → −25 · ≥ 1.5× → +5 · ≥ 2× → +10 (e.g. a remote role paid in dollars) | −25 … +10 |

**5b. Closed postings** — company boards list every open job, so after a fetch a job whose
Greenhouse/Lever/Ashby posting is gone is marked **closed**: it leaves your to-do lists (greyed in
*All*, "Posting closed" date in *Applications*), keeps its score and history, and reopens if it is
listed again. Jobs seen only on search sites are never closed; a failed or empty board answer
never closes anything.

**5. Dedupe** — the same job seen on LinkedIn, Naukri, Google Jobs and the company's own board
becomes **one** row, with one *sighting* per source. Matching uses a normalised
company + title + city key that ignores company suffixes and domain endings (`Acme Pvt Ltd`,
`Acme.com` → `acme`), a company name or city at the start/end of a title, "Hiring for…"
prefixes, bracketed text and job ids, so `Acme - Backend Engineer - Bangalore` matches
`Backend Engineer` at Acme in Bengaluru. Jobs you applied to or skipped are never shown again.
The official ATS link is preferred for applying. Different spellings of a stack are stored as one
(`nodejs` → `node.js`, `golang` → `go`; list in `src/job_agent/stacks.py`).

**6. Score — `/hunt` in Claude Code**
- Optionally reads your LinkedIn/Naukri **alert emails** (alert senders only) and imports them.
- Takes the top N unscored jobs and scores each one against your resume files with this rubric:

| Part | Points | Rule |
|---|---|---|
| Stack coverage | 20 | required stacks you have ÷ required stacks listed (Go, Python, Java, Node with 3 matched → 15) |
| Other must-haves | 30 | required frameworks / DBs / cloud / AI tools you have ÷ total |
| Experience | 20 | minimum years: 0–1 → 20 · 2 → 16 · 3 → 10 · not stated → 15 |
| Role fit | 20 | from your profile's `triage.role_fit` table, e.g. backend / AI-backend 20 · full-stack (backend-heavy) 16 · platform 14 · ML research 8 · frontend-heavy 5 |
| Location | 10 | target city or remote in your `country` → 10 |

A **hard blocker** (e.g. the only required language is one you don't have, or stated pay below
your `min_pay`) caps the score at 49; `save-score` refuses a low-pay score without one.
Levels: **≥80 strong · 65–79 good · 50–64 possible · <50 low**. Scores *rank* jobs; they never
remove them. `save-score` rejects any score whose parts don't add up.

**7. Apply — `job-agent apply <id>`**
- Picks the resume version (e.g. *full-stack* when the title mentions full stack / React /
  Next.js, otherwise *main*), re-renders it only if you edited it, and copies it as
  `private/output/applications/<date>/First_Last_SDE1_<Company>.pdf` — a **hard link** to the
  version PDF, so it takes no extra disk space; editing your resume later re-renders into a new
  file, so each application keeps exactly the resume that was sent. The database records which
  version and file each application used.
- Prints the application channel (Greenhouse / Lever / Ashby form, LinkedIn, Naukri, company site),
  the link, and your form answers. Warns if the job isn't scored or you applied to the same
  company in the last 30 days.

**8. Fill — `job-agent fill <id>`**
- Opens the form in **Chrome** (its own saved profile in `private/browser-profile/`, so sites see a
  returning browser and show fewer CAPTCHAs), matches questions by their label, and fills only
  *empty* ones:
  - text boxes, dropdowns, searchable dropdowns, radio buttons and Yes/No buttons;
  - from *your* facts: name, contact, links, location, country, education (school, degree,
    field, GPA, year), notice period, relocation, experience;
  - **"How did you hear about this job?"**: from where the job was actually found (company
    board → "Company website", LinkedIn alert → "LinkedIn", Google Jobs → "Job board");
  - **"Have you worked here before?"**: your usual answer, "Yes" for your `past_employers`;
  - your **approved answers** for this job (`answers.yaml`) and an approved cover letter.
- A dropdown option is picked only when it clearly matches; otherwise the question is left for
  you. Demographic questions (gender, race, veteran, disability) are answered only if you opt in
  (`private/voluntary.yaml`); consent boxes and Submit are never touched.
- Saves every question it couldn't answer to `applications/job-<id>/questions.yaml` (see
  [company questions](#company-specific-questions-claude-drafts-you-approve)), uploads the
  resume, waits, then asks *"Did you submit?"* — and records it only if you say yes.
- **CAPTCHAs** may still appear (usually when you click Submit): solve them yourself. The agent
  never hides that it is automated and never solves CAPTCHAs (D-003).
- Works for Greenhouse, Lever and Ashby forms. Company career sites (Workday etc.), LinkedIn,
  Naukri and other job sites are applied to by you, with the resume `apply` prepared.

**9. Track — `private/output/job-tracker.xlsx`**
- One workbook (day-by-day activity, every application with its dates, every job), **refreshed
  automatically** after every command that changes data (`fetch`,
  `fetch-deep`, `import`, `save-score`, `apply`, `fill`, `done`, `skip`, `mark`, …). See
  [Your job tracker](#-your-job-tracker-excel).

---

## 🚀 Quick start

> **Easiest:** clone the repo, open Claude Code in it and type **`/setup`** — see
> [Guided setup](#-guided-setup-with-claude-setup). The manual route below is for people who already
> have uv, Docker and Chrome; otherwise see the [full setup](#-full-setup-on-a-new-laptop).

```sh
git clone <your-fork-url> job-agent && cd job-agent
cp .env.example .env
docker compose up -d db
uv sync
uv run alembic upgrade head
uv run job-agent check-config --db        # → "ok  database connection"

mkdir -p private/resumes
cp config/profile.example.yaml private/profile.yaml
cp config/facts.example.yaml   private/facts.yaml
# edit both files, add your resume HTML files, build your company list (see below)

uv run job-agent fetch                     # first discovery run
uv run job-agent pending                   # what's waiting to be scored
```

---

## 🤖 Guided setup with Claude (`/setup`)

Setting this up for yourself or a friend? Let Claude Code do it:

```sh
git clone <your-fork-url> job-agent && cd job-agent
claude            # then type:  /setup
```

The `/setup` skill (`.claude/skills/setup/SKILL.md`) walks through eight phases:

| Phase | What Claude does | What the person does |
|---|---|---|
| 1. Machine check | checks Git, uv, Docker, Chrome; installs uv if missing | installs Docker Desktop / Chrome if asked (they need a password) |
| 2. Bootstrap | `.env`, `./scripts/start.sh` (database, dependencies, migrations), tests | — |
| 3. Interview | asks short questions, one topic at a time: identity, target roles, cities and country, experience, stacks, role fit, dream companies, resume, form facts | answers (any question can be skipped) |
| 4. Config | writes `private/profile.yaml`, `facts.yaml`, `triage_notes.md` and validates them | reviews |
| 5. Resumes | turns their resume into one-page HTML version(s) from `config/resume.template.html` — real content only — and checks each PDF | **approves each version** |
| 6. Companies | proposes companies for their field, verifies boards against the live APIs, flags look-alike matches | adds / removes companies |
| 7. First run | `fetch`, shows passed / rejected counts and the top jobs | — |
| 8. Hand-over | explains the daily routine, job alerts, Gmail sign-in and the optional morning schedule | sets up job alerts on LinkedIn / Naukri |

Nothing personal leaves `private/`, nothing is invented, and existing files are never overwritten
without asking.

---

## 💻 Full setup on a new laptop

### 1. Prerequisites

| Tool | Why | Install |
|---|---|---|
| **Git** | get the code | preinstalled on macOS (`xcode-select --install`), `sudo apt install git` on Ubuntu |
| **uv** | Python 3.12 + dependencies + lock file | `curl -LsSf https://astral.sh/uv/install.sh \| sh` — or `pipx install uv` / `pip install uv` |
| **Docker Desktop** (or Docker Engine) | local PostgreSQL | [docker.com](https://www.docker.com/products/docker-desktop/) |
| **Google Chrome** | resume PDFs + form filling | [google.com/chrome](https://www.google.com/chrome/) |
| **Claude Code** | the `/hunt` scoring routine (optional but recommended) | [claude.com/claude-code](https://claude.com/claude-code) |

Supported: **macOS** and **Linux**. Windows is untested — use **WSL2** with Docker Desktop's WSL
backend and set `CHROME_PATH` (see [configuration](#3-environment-variables-env)).

> **Homebrew can't install packages?** If `brew` complains about outdated Command Line Tools,
> install uv without it: `python3 -m venv ~/.local/share/uv-venv && ~/.local/share/uv-venv/bin/pip install uv && ln -s ~/.local/share/uv-venv/bin/uv ~/.local/bin/uv`,
> then add `export PATH="$HOME/.local/bin:$PATH"` to `~/.zshrc`.

### 2. Get the code and dependencies

```sh
git clone <your-fork-url> job-agent
cd job-agent
uv sync                      # creates .venv with Python 3.12 and all locked dependencies
uv run job-agent version     # → 0.1.0
```

### 3. Environment variables (`.env`)

```sh
cp .env.example .env         # .env is git-ignored — never commit it
```

| Variable | Default | When to change |
|---|---|---|
| `DATABASE_URL` | `postgresql://job_agent:job_agent@localhost:5432/job_agent` | if you change the Postgres port/password |
| `CHROME_PATH` | macOS Chrome path | Linux: `/usr/bin/google-chrome`; WSL/other: your Chrome binary |
| `TIMEZONE` | `Asia/Kolkata` | your timezone (names raw-snapshot folders) |
| `LOG_LEVEL` | `INFO` | `DEBUG` when troubleshooting |
| `LOG_FORMAT` | `text` | `text` = logfmt `key=value` lines; `json` = one JSON object per line (for log tools) |
| `OPEN_TRACKER_AFTER_HUNT` | `true` | `/hunt` ends by opening the tracker on the **Scored** sheet; `false` = terminal summary only |
| `SCHEDULE_ENABLED` / `SCHEDULE_TIME` | `false` / `08:30` | the toggle for the automatic morning run (`job-agent daily`); apply with `./scripts/start.sh` |
| `HTTP_TIMEOUT_S` | `20` | seconds before a request to a job board gives up |
| `HTTP_CONCURRENCY` | `8` | company boards fetched in parallel (1–16; lower it on a slow connection) |
| `MONID_API_KEY` | empty | optional, paid: only for `fetch-deep` / `/deep-hunt` (see [Monid](#7-deep-hunt-optional-paid--more-jobs-from-google-jobs-via-monid)) |
| `TRACKER_FILE` | `private/output/job-tracker.xlsx` | where the always-current workbook is written |
| `AUTO_EXPORT` | `true` | `false` stops the automatic workbook refresh (run `export` yourself) |
| `GOOGLE_CREDENTIALS_FILE` | `private/google/credentials.json` | the Google OAuth client for Gmail job alerts (see "Gmail job alerts") |
| `GOOGLE_SHEET_ID`, `TELEGRAM_*` | empty | reserved for [future integrations](#-future-scope) |

### 4. Database with Docker

```sh
docker compose up -d db                  # PostgreSQL 16, data in a named volume "pgdata"
                                         # restart: unless-stopped → starts with Docker from now on
docker compose ps                        # → job-agent-db-1 … (healthy)
uv run alembic upgrade head              # create / upgrade tables
uv run job-agent check-config --db       # → ok  database connection
```

| Task | Command |
|---|---|
| Stop the database (data kept) | `docker compose stop db` |
| Start it again | `docker compose up -d db` (or `./scripts/start.sh`) |
| See logs | `docker compose logs -f db` |
| Open a SQL shell | `docker compose exec db psql -U job_agent -d job_agent` |
| ⚠️ Delete **all** data | `docker compose down -v` |

**Viewing data in pgAdmin / DBeaver / TablePlus:** host `localhost`, port `5432`, database
`job_agent`, user `job_agent`, password `job_agent` (bound to `127.0.0.1` only; change it in
`docker-compose.yml` and `DATABASE_URL` for anything beyond a personal laptop).

**Port 5432 already taken** (e.g. another PostgreSQL installed on the machine)? Either stop that
service, or change `"127.0.0.1:5432:5432"` to `"127.0.0.1:5433:5432"` in `docker-compose.yml`
and set the same port in `DATABASE_URL`.

### 5. Verify everything

```sh
uv run pytest                    # unit tests (fast, no services)
uv run pytest -m integration     # needs the database
uv run pytest -m browser         # needs Chrome; fills fake forms and asserts nothing is submitted
```

---

## 🔁 Starting it again any day

You can stop and come back whenever you like — your data is kept in Docker's `pgdata` volume.

```sh
cd path/to/job-agent
./scripts/start.sh        # starts Docker Desktop if needed, the database, syncs dependencies,
                          # applies migrations and runs check-config — safe to run any time
claude                    # then:  /hunt        (optional, paid: /deep-hunt)
```

Your tracker is always at `private/output/job-tracker.xlsx`.

- The database has `restart: unless-stopped`, so once Docker Desktop is running it comes back by
  itself — even after a reboot — unless you stopped it with `docker compose stop db`.
- To pause everything: `docker compose stop db` (and quit Docker Desktop if you like).
- Only `docker compose down -v` deletes the data.

---

## 🎛️ Make it yours: what to change

Everything personal lives in **`private/`** (git-ignored). Create it from the examples:

```sh
mkdir -p private/resumes
cp config/profile.example.yaml private/profile.yaml
cp config/facts.example.yaml   private/facts.yaml
```

### 1. `private/profile.yaml` — who you are and what you want

| Section | Key | Meaning |
|---|---|---|
| `candidate` | `first_name`, `last_name`, `role_tag` | used in resume filenames: `First_Last_<role_tag>_<Company>.pdf` |
| `targets` | `title_keywords` | a title must contain one (e.g. software engineer, sde, backend, ai engineer) |
| | `exclude_title_words` | titles containing these are dropped (senior, lead, manager, intern…) |
| | `locations` | cities with aliases, e.g. `{name: Bengaluru, aliases: [Bangalore]}` |
| | `country` | the country job sites are searched in, and where "remote" roles must be |
| | `allow_remote` | keep remote roles located in `country` |
| | `max_experience_years` | jobs whose *minimum* exceeds this are dropped |
| | `min_pay` | minimum **yearly** pay written like a job post: `"10 LPA"`, `"$120k a year"`, `"€60,000 per year"`, `"£45k"`. A job whose **stated** pay has a lower midpoint is ranked low (−25 pre-score, score capped at 49), never removed; pay ≥ 1.5× / 2× your minimum gets +5 / +10. Unstated pay has no effect. (`min_pay_lpa: 10` still works) |
| | `pay_rates` | your exchange rates into `min_pay`'s currency, e.g. `{USD: 88, EUR: 100}` for an INR minimum: lets a "$60k–$80k a year" job be compared (shown as `$60k-$80k/yr (~52.8-70.4 LPA)`). **You keep them current**; a currency without a rate is shown but not compared |
| | `allow_remote_worldwide` | also keep remote roles open worldwide / in your region when nothing ties them to another country (default `false`) |
| | `target_stacks` / `skip_stacks` | your stacks / stacks you don't target (drives filtering + stack coverage). List every spelling you want found (`node.js`, `nodejs`); they are stored as one name |
| | `priority_companies` | dream companies, boosted in the pre-score |
| `resumes.versions` | `name`, `path`, `trigger_keywords` | one version with **no** triggers is the default; others are chosen by keywords |
| `triage` | `score_top_n`, thresholds | how many jobs `/hunt` scores per run (default 20; `/hunt 30` for one run); strong/good/possible cut-offs |
| | `role_fit` | points (0–20) per kind of role, e.g. `backend / AI-backend: 20` — **edit for your field** |
| `prescore` | `strong_title_keywords` | titles that get full title points in the ranking |
| | `stack_families` | interchangeable stacks counted once, e.g. `python: [python, django, fastapi]` (empty = each stack on its own) |
| `jobspy` | `search_terms`, `sites`, `hours_old`, `results_per_search` | job-site searches (default sites: naukri, indeed) |

The file is validated on every load — typos and unknown keys produce a clear error.

### 2. `private/facts.yaml` — answers for application forms

Name, email, phone, location, country, current company/title, LinkedIn/GitHub/portfolio,
education (`school`, `degree`, `field_of_study`, `gpa`, `graduation_year`), `career_start` (`"YYYY-MM"` — total experience is **computed** from it), notice
period, current/expected CTC, `share_current_ctc` (true/false), relocation, work authorization,
`worked_here_before` (your usual answer, e.g. "No") and `past_employers` (where it's "Yes").

**Optional demographic questions — `private/voluntary.yaml` (opt-in).** Gender, pronouns, race /
ethnicity, Hispanic/Latino, veteran, disability, sexual orientation and transgender questions are
voluntary, so `fill` leaves them to you by default. To have them answered, copy
`config/voluntary.example.yaml` to `private/voluntary.yaml`, fill in the ones you want and set
`enabled: true`. Empty ones use `default` (e.g. `"Prefer not to say"`, which also matches
"Decline to self-identify", "I don't wish to answer", …) or stay with you. Consent boxes are
never ticked and Claude never drafts these answers.

Leave a value empty and it shows as **`ASK`** — it is never guessed. Current CTC is only ever
filled into a form when `share_current_ctc: true`.

### 3. `private/resumes/*.html` — your resume versions

One-page HTML resumes (e.g. `main.html`, `fullstack.html`) referenced by `profile.yaml`. Start from
[`config/resume.template.html`](config/resume.template.html) (it already passes every check).
Requirements, all checked automatically when rendering:
- your **name is the first text** on the page;
- the contact line uses visible `" | "` separators and contains **one** email;
- it fits on **one page**; no `·` separators.

```sh
uv run python scripts/render_resume.py private/resumes/main.html /tmp/check.pdf --name "Jane Doe"
uv run python scripts/wrap_report.py private/resumes/main.html     # find lines wasting space
```

### 4. `private/companies.yaml` — which company boards to read

List candidates in `private/company_candidates.txt` (one per line; `Name | slug1, slug2` to hint
board names), then verify them against the live public APIs:

```sh
uv run python scripts/verify_ats_boards.py private/company_candidates.txt private/companies.yaml
```

The script records which board each company uses and how many jobs are in your region (your
profile's cities, aliases and country — `--profile` to use another file), and lists
unverified names separately — nothing is guessed. Check a few matches by hand: a short slug can
belong to a different company.

### 5. `private/triage_notes.md` — optional scoring notes
Anything specific to you that `/hunt` should know, e.g. *"Go: basics only — count it, but say
so"* or *"AI integration work counts as backend experience"*. Kept private; read if present.

### 6. Claude Code — the `/hunt` routine
1. Open Claude Code in the repo folder.
2. Run `/hunt` (or `/hunt 5`). The skill lives in `.claude/skills/hunt/SKILL.md` — edit it to
   adjust the rubric or the summary format.
3. For LinkedIn/Naukri alerts: set up job alerts on those sites (daily email) and sign in once with
   `uv run job-agent gmail-login` (section 6b). `/hunt` then imports them with `fetch-alerts`;
   Claude's own Gmail connector is only a fallback when no account is signed in.

### 6b. Gmail job alerts (read-only, without Claude's connector)
1. [Google Cloud console](https://console.cloud.google.com/) → create a project → **APIs & Services → Library → Gmail API → Enable**.
2. **OAuth consent screen**: External, app name "job-agent", your email; add the scope `gmail.readonly`; under **Test users** add every Google account you'll sign in with.
3. **Credentials → Create credentials → OAuth client ID → Desktop app** → download the JSON to `private/google/credentials.json` (or set `GOOGLE_CREDENTIALS_FILE`).
4. `uv run job-agent gmail-login` (browser sign-in; repeat for more accounts) → `uv run job-agent fetch-alerts`.
Only alert senders are searched; nothing is sent, changed or stored except job links. In "Testing" mode Google expires the sign-in after 7 days: run `gmail-login` again. `gmail-accounts` lists accounts, `gmail-logout <email>` removes one.

### 7. `/deep-hunt` (optional, paid) — more jobs from Google Jobs via Monid
[Monid](https://monid.ai) is a pay-per-call gateway; through it, job-agent searches **Google Jobs**,
which lists jobs from LinkedIn, Instahyre, Cutshort, Wellfound and company career pages. It is a
**separate path that runs only when you ask** — `fetch` and `/hunt` never call it.

1. Sign up at [app.monid.ai](https://app.monid.ai) (new accounts get $1 free credit), create an API
   key and put it in `.env` as `MONID_API_KEY=...` (never paste it anywhere else).
2. `uv run job-agent fetch-deep --dry-run` — free: shows the searches, worst-case cost and balance.
3. Either `uv run job-agent fetch-deep` (fetch + pre-scores in the terminal) **or** `/deep-hunt` in
   Claude Code (fetch + full scores for the Monid jobs). Both skip the fetch if Monid already ran in
   the last 12 hours, so running both never charges twice; `fetch-deep --force` fetches again.

Defaults: your search terms × your first city × 3 pages ≈ 21 calls ≈ **$0.003 per run**, capped at
$0.02 (`--max-cost`). `--all-cities` searches every target city. If the balance runs out the run
stops cleanly and the free path is unaffected. Only search terms and the city are sent to Monid.

---

## 🌍 Use it for any role (e.g. data scientist)

Nothing in the engine is specific to software engineering or to one country. To switch roles you
change **config and content only**:

| Change | Where | Data scientist example |
|---|---|---|
| Titles to keep / drop | `targets.title_keywords` / `exclude_title_words` | data scientist, ML engineer, applied scientist, data analyst |
| Stacks | `targets.target_stacks` / `skip_stacks` | python, sql, pandas, scikit-learn, pytorch, spark |
| Ranking | `prescore.strong_title_keywords`, `prescore.stack_families` | `deep_learning: [pytorch, tensorflow]`, `data: [sql, spark]` |
| Role fit for scoring | `triage.role_fit` | applied ML 20 · ML engineering 18 · analytics 14 · data engineering 12 · research-only 8 |
| Resume versions | `resumes.versions` + HTML files | `ml` (pytorch, deep learning, nlp), `analytics` (tableau, a/b testing), `main` (default) |
| Searches | `jobspy.search_terms` | data scientist, machine learning engineer, data analyst |
| Country / cities | `targets.country`, `targets.locations` | any country JobSpy supports, any cities |
| Filename tag | `candidate.role_tag` | `DS` → `Jane_Doe_DS_<Company>.pdf` |
| Companies | `company_candidates.txt` → verify script | data-heavy companies |
| Personal scoring notes | `private/triage_notes.md` | e.g. "Spark: coursework only" |

A complete, validated example is included:

```sh
cp config/profile.example.data-scientist.yaml private/profile.yaml
```

Everything else — discovery, snapshots, filters, dedupe, score validation, `apply`, `fill`, the
tracker and reports — works unchanged.

---

## 📅 Daily usage

```text
You                                   job-agent
───                                   ─────────
/hunt                         ──►   fetch (if >12 h old) → import alert emails → score top 20
                                ◄──   ranked table · top 5 with links + resume version · blockers
job-agent apply 42              ──►   Jane_Doe_SDE1_Acme.pdf + link + form answers (+ warnings)
job-agent fill 42               ──►   Chrome opens, fields filled, resume uploaded
(review, answer custom questions, click Submit)
"Did you submit?" → y           ──►   recorded as applied, follow-up in 7 days
job-agent tracker               ──►   table of applications by status, FOLLOW UP flags
job-agent report                ──►   daily summary (saved to private/reports/<date>.md)
open private/output/job-tracker.xlsx  every job and application, always up to date

/deep-hunt  (optional, paid)        ──►   Google Jobs via Monid → score only those jobs
```

Example `apply` output:

```text
#42 Backend Engineer - Acme | 86 (strong)
apply via: Greenhouse form on the company board
link: https://job-boards.greenhouse.io/acme/jobs/123
resume (main): private/output/applications/2026-12-18/Jane_Doe_SDE1_Acme.pdf
answers for the form:
  Full name            Jane Doe
  Total experience     1 year 5 months (since 2025-07)
  Notice period        ASK
fill these in private/facts.yaml: Notice period
after you submit: job-agent done 42 [--ref <confirmation>]
```

### Company-specific questions (Claude drafts, you approve)

Questions like *"Why do you want to work at Acme?"* can't come from your facts. The flow:

```text
1. job-agent fill 42 --dry-run     reads the form without a window; saves the questions it
                                   couldn't answer → private/output/applications/job-42/questions.yaml
2. In Claude: "answer the questions for 42"
                                   Claude reads the job description, your resume files and facts,
                                   drafts each answer, shows them to you; you edit / approve.
                                   Opinion questions come from the job description; experience
                                   questions only from your real resume (no new claims, numbers or
                                   tech); factual or legal ones it can't know are marked ASK.
                                   Approved answers → applications/job-42/answers.yaml
3. job-agent fill 42               fills facts + approved answers + cover letter; you review,
                                   solve any CAPTCHA, and click Submit yourself.
```

`answers.yaml` is plain YAML you can edit (`answers: {"Why Acme?": "…"}`); questions are matched
by their text, ignoring case and `*`. Demographic questions are never drafted.

Applying through LinkedIn Easy Apply or Naukri stays **manual**: run `apply` for the resume and
answers, apply on the site, then `job-agent done <id>`.

Listing commands (`pending`, `tracker`, `show`, `gaps`, `fetch-deep`) print coloured tables;
links in them are clickable in terminals that support it (iTerm2, VS Code, recent Terminal.app).

---

## 📊 Your job tracker (Excel)

**One file: `private/output/job-tracker.xlsx`.** It is rewritten automatically after every command
that changes data, so it always shows the current state. `job-agent export --open` refreshes and
opens it yourself.

| Sheet | What's in it |
|---|---|
| **Summary** | one vertical page (lines up in Numbers, Excel and Sheets): *At a glance* (waiting to be scored, scored, applied all-time and last 7 days, interviews, follow-ups due) · jobs by source · scores by level · applications by status · top 10 to apply |
| **By day** | one row per day, newest first: jobs **found**, **scored**, resumes **prepared**, applications **submitted**, and the companies you applied to that day — with totals |
| **Applications** | rows turn **light green** when applied, **green** at interview, **light red** if rejected (plain = prepared, not sent yet) · every job you started on: status, **prepared on**, **applied on**, **follow up** (red **DUE** when it's time), last update, confirmation id, score, resume version and file, notes, apply link — newest first |
| **To score** | **every** fetched job that passed your filters but isn't scored yet, best pre-score first: source, posted date, pay (if stated), stacks, **how to apply** and links — apply straight from here if you don't want to wait for scoring (`job-agent apply <id>` works without a score) |
| **Scored** | scored jobs, best first; level coloured (strong / good / possible / low), gaps and blockers, **how to apply** |
| **All** | every column for every job, with the same green/red rows (inactive jobs in grey) |

Every sheet has a frozen header, filter buttons and the **full link text** in the link columns, so
you can see or copy a link in any viewer. The workbook is a **view** rebuilt from the database:
mark progress with `job-agent done <id>` / `mark <id> interview|rejected` (or tell `/hunt`), not
by editing cells — edits are replaced at the next refresh. Applied jobs leave the *To score* and
*Scored* lists, which stay your to-do lists.

**Opening it**

| Where | How | Links |
|---|---|---|
| **Numbers / Excel** (best) | double-click the file, or `job-agent export --open` | clickable |
| **Google Sheets** | upload to Google Drive → *Open with Google Sheets* | clickable |
| **VS Code** | install the *Excel Viewer* extension (`code --install-extension GrapeCity.gc-excelviewer`), then click the file (or *Open With… → Excel Viewer*) | shown as text — copy them, or use `job-agent apply <id>`, which opens the link in your browser |

VS Code alone can't show `.xlsx` (it is a zipped binary format, not text). For a plain-text view use
`job-agent export --csv` (`job-tracker.csv`; colourised by the *Rainbow CSV* extension).

---

## 📖 Command reference

All commands: `uv run job-agent <command> --help`.

| Command | What it does |
|---|---|
| `fetch [--sources ats,jobspy] [--if-stale H] [--company NAME] [--dry-run]` | discover → snapshot → filter → save |
| `open-tracker [--sheet S] [--force]` | refresh and open the tracker (default sheet Scored); what `/hunt` runs last — obeys `OPEN_TRACKER_AFTER_HUNT` unless `--force` |
| `daily [--scheduled]` | everything except scoring: database up, `fetch` (if > 12 h old), Gmail alerts, tracker — what the morning schedule runs |
| `schedule [status\|sync]` | show / apply the morning schedule from `.env` (`SCHEDULE_ENABLED`, `SCHEDULE_TIME`; macOS launchd) |
| `gmail-login` · `gmail-accounts` · `gmail-logout <email>` · `fetch-alerts [--days N]` | Gmail job alerts, read-only (see Gmail job alerts) |
| `fetch-deep [--dry-run] [--force] [--pages N] [--max-cost USD] [--all-cities] [--if-stale H]` | **paid, optional**: Google Jobs via Monid → same filters/dedupe; lists new jobs by pre-score. Skips (no charge) if Monid ran in the last 12 h unless `--force` |
| `rekey` | recompute stored dedupe keys after the normalisation rules change (reports possible duplicates) |
| `refilter --days N` | re-apply the current rules to saved snapshots (no fetching); hides stored jobs that now fail |
| `import [URL …] [--file F] [--source alert\|manual] [--force] [--no-fetch]` | add jobs from alert emails or links you found; lines: `url \| title \| company \| location` |
| `jobs [--limit N] [--only all\|scored\|unscored] [--json]` | open jobs not applied to: scored first, then by pre-score, with *how to apply* (used by `/apply` and `scripts/jobs.sh`) |
| `pending [--limit N] [--json] [--source S]` | unscored jobs, best pre-score first (`--json` includes descriptions for `/hunt`; `--source monid` for `/deep-hunt`) |
| `save-score <id> --file score.json` | validate and save a score (parts within limits, sum matches, blocker cap, level agrees) |
| `show <id> [--json]` | one job as a detail card (`--json`: everything incl. the description): links, pre-score, experience, stacks, sources, every score with breakdown, status |
| `gaps [--days N]` | most-requested skills you're missing, across recent scores |
| `apply <id> [--resume VERSION] [--no-open]` | resume copy + link + form answers; never submits |
| `fill <id> [--resume VERSION] [--dry-run]` | fill the ATS form in Chrome; `--dry-run` = headless, report only |
| `done <id> [--ref R]` | record a submission you made (refuses duplicates) |
| `skip <id> [--reason TEXT]` | hide a job from the queue (kept, not deleted) |
| `mark <id> interview\|rejected [--note TEXT]` | record an outcome |
| `tracker` | applications table by status: score, resume, applied date, follow-up (red when due) |
| `report [--hours N]` | summary: discovered, scored, prepared, applied, top 5, blockers |
| `export [-o FILE] [--open] [--csv]` | refresh `private/output/job-tracker.xlsx` now (it also refreshes itself after every change); `--open` opens it; `--csv` writes `job-tracker.csv` instead. See [Your job tracker](#-your-job-tracker-excel) |
| `check-config [--db]` | validates profile, resume files, facts (ASK count) and company list; optional integrations; DB connectivity (never prints secrets) |

---

## 🗄️ Data: what is stored where

### Database (PostgreSQL)

| Table | Contents |
|---|---|
| `companies` | company names (normalised for matching) |
| `jobs` | each job that passed the filters: title, location, links, description, posted/discovered dates, experience range, stacks found, pre-score, active flag |
| `job_sightings` | where and when each job was seen (one row per source) |
| `evaluations` | every score: total, level, points per rubric part, must-haves met, gaps, blockers, reasoning |
| `applications` | status, resume version and file, prepared date, applied date, confirmation id, follow-up date, last update, notes |
| `runs` | each fetch / fetch-deep / import / refilter: counts, reject reasons, errors, snapshot paths, Monid calls and cost |

Rules enforced **by the database itself**: one row per job, one sighting per source posting, at most
one application per job, scores within 0–100, valid status values, and *applied* requires an applied
date. Schema changes only through Alembic migrations.

### Files (`private/`, git-ignored)

```
private/
  profile.yaml · facts.yaml · triage_notes.md · companies.yaml · company_candidates.txt
  resumes/main.html · resumes/fullstack.html
  raw/<date>/run-N.jsonl.gz · run-N-rejected.csv     # 30-day retention
  output/versions/<version>.pdf                     # rendered resume cache
  output/applications/<date>/First_Last_SDE1_<Company>.pdf   # hard links to the version PDF
  output/applications/job-<id>/questions.yaml · answers.yaml · cover_letter.txt
  voluntary.yaml                                    # opt-in demographic answers (enabled: false by default)
  browser-profile/                                  # fill's own Chrome profile (cookies; owner-only)
  output/job-tracker.xlsx                           # your tracker, refreshed after every change
  output/job-tracker.csv                            # only if you run `export --csv`
  triage/<date>/<job_id>.json                       # scores written by /hunt
  google/credentials.json · google/token-<email>.json  # Gmail OAuth client + sign-ins (owner-only)
  inbox/<date>-alerts.txt                           # only with Claude's Gmail connector (fallback)
  logs/daily.log                                    # the morning schedule's output
  reports/<date>.md
  backups/                                          # database dumps you make (pg_dump)
```

**Start completely fresh** (keeps your setup — profile, facts, resumes, companies, Google sign-in,
`.env`): back up, then clear the data:
```sh
docker compose exec -T db pg_dump -U job_agent -d job_agent | gzip > private/backups/before-reset.sql.gz
docker compose exec -T db psql -U job_agent -d job_agent \
  -c "TRUNCATE job_sightings, evaluations, applications, jobs, runs, companies RESTART IDENTITY CASCADE;"
rm -rf private/raw/* private/triage/* private/reports/* private/output/versions private/output/applications private/output/job-tracker.*
```
Restore a backup: `gunzip -c private/backups/<file>.sql.gz | docker compose exec -T db psql -U job_agent -d job_agent`
(into an empty database: `docker compose down -v && docker compose up -d db` first).

---

## 🧪 Testing and quality

```sh
uv run ruff check . && uv run ruff format --check .   # lint + formatting
uv run mypy                                           # strict type checking
uv run pytest                                         # unit tests
uv run pytest -m integration                          # database tests (each rolls back)
uv run pytest -m browser                              # Chrome form-filling tests
```

- **Unit tests** cover parsers (built from real API response shapes), filters, pre-score, dedupe
  keys (including job-aggregator title variants), stack-name merging, the scoring contract
  (including the agreed worked examples), resume version picking, the importer's rate-limit
  behaviour, form-field matching, the Monid source (cost cap, empty balance, retries, link choice —
  no network), the Excel workbook (sheets, ordering, links, colours, due follow-ups) and the
  automatic workbook refresh.
- **Integration tests** cover upserts and cross-source dedupe, re-keying, database constraints,
  triage queries (incl. `--source monid` and separate Monid run tracking), the apply → done →
  outcome lifecycle, reports and exports (dates in your timezone).
- **Browser tests** fill local fake Greenhouse/Lever forms and assert the form was never submitted.
- **CI** (`.github/workflows/ci.yml`) runs on every push: lint, format, types and unit tests, plus
  a second job with a PostgreSQL 16 service that applies all migrations, checks the models match
  them (`alembic check`) and runs the integration tests.

---

## 🛠️ Troubleshooting

| Symptom | Fix |
|---|---|
| Want machine-readable logs | `LOG_FORMAT=json uv run job-agent fetch 2> fetch.log.jsonl` |
| `failed database connection` | `docker compose up -d db`; check `docker compose ps` says *healthy* |
| `password authentication failed` / port in use | another PostgreSQL owns 5432 — stop it or move this one to 5433 (see [Docker](#4-database-with-docker)) |
| `uv: command not found` | add `~/.local/bin` to `PATH`, or reinstall uv |
| PDF / `fill` errors about Chrome | install Chrome or set `CHROME_PATH` in `.env` |
| Resume render: "expected 1 page, got 2" | tighten wording; `scripts/wrap_report.py` shows lines with only a word or two |
| `jobspy linkedin: 429` | expected — LinkedIn rate-limits logged-out clients; use alert emails |
| `fill` times out loading a page | some boards are slow; retry, or apply with `apply` + manual form |
| `fill`: Chrome "profile in use" error | close the other `fill` window first (one window per profile) |
| A CAPTCHA appears in `fill` | solve it yourself; it gets rarer as the saved profile builds up history |
| `fill` picked nothing in a dropdown | no option clearly matched your fact; choose it yourself, or add an approved answer to `answers.yaml` |
| A good job was rejected | open `private/raw/<date>/run-N-rejected.csv`, adjust `profile.yaml`, run `refilter --days 7` |
| `alembic check` reports drift | create a migration: `uv run alembic revision --autogenerate -m "…"` and review it |
| `.xlsx` shows "binary file" in VS Code | install the *Excel Viewer* extension, or open it in Numbers / Excel / Google Sheets — see [tracker](#-your-job-tracker-excel) |
| Links in the workbook don't open in VS Code | the viewer shows them as text: copy the link, open the file in Numbers / Sheets, or run `job-agent apply <id>` |
| `monid: MONID_API_KEY is not set` | Monid is optional — add a key to `.env` only if you want it |
| `skipped Monid … (no charge)` | it already ran in the last 12 h; `/deep-hunt` scores those jobs, `fetch-deep --force` fetches again (charged) |
| `Monid balance is empty` | top up at app.monid.ai, or keep using the free path (`/hunt`) |
| `rekey` lists "possible duplicates" | two stored jobs now look like the same job; check both with `show <id>` and `skip` one |

---

## 🔒 Privacy and safety

- `private/` and `.env` are git-ignored; the repo contains only code, tests, docs and *examples*.
- No secrets are logged or printed (`check-config` shows only whether a setting exists).
- Job sites are never logged in to; Easy Apply / Naukri apply are never automated.
- Gmail access is **read-only** (`gmail.readonly`), searches **only job-alert senders**, and keeps
  only job links, titles, companies and locations. Each sign-in is a token file in
  `private/google/` (owner-only); `job-agent gmail-logout <email>` removes it, and you can revoke
  access any time in your Google account (Security → Third-party access).
- Form filling never clicks a submit button (only Yes/No answer buttons); submissions are
  always yours. Demographic questions are answered only if you opt in (`private/voluntary.yaml`).
- `fill`'s Chrome profile (`private/browser-profile/`) holds cookies for the sites you visit in
  it; it stays on your machine and is git-ignored. Delete the folder to reset it.
- Monid (optional) receives only your search terms and city; it runs only when you ask, with a
  cost cap per run.

---

## 🚧 Limitations

- **LinkedIn search** is rate-limited for logged-out clients, so LinkedIn jobs come from your alert
  emails; their full descriptions load only when LinkedIn allows (otherwise they're scored from
  title, company and location).
- **Gmail sign-in** expires every 7 days while the Google app is in "Testing" mode — run
  `job-agent gmail-login` again.
- **The morning schedule** is macOS-only (Linux: a cron line is printed); scoring is never scheduled.
- **Workday, SmartRecruiters, iCIMS and custom career sites** aren't read directly; their jobs
  arrive via Naukri/Indeed/alerts or Google Jobs (Monid), and their forms are filled by hand.
- **Google Jobs results (Monid)**: about 40% have no posted date and descriptions can be short;
  most link to job sites rather than the company's own form.
- **Form filling** handles text fields, dropdowns, searchable dropdowns, radio and Yes/No
  buttons, and resume upload. Date pickers, multi-select checkboxes, consent boxes and anything
  without a clear match are left to you. Matching is by label text, so unusual wording can be
  missed (it then shows up in `questions.yaml`).
- **Scoring** runs inside Claude Code, so it is interactive (and uses your Claude plan), not
  unattended.
- Tested on macOS; Linux should work; Windows only via WSL2 (untested).

---

## 🔭 Future scope

| Idea | What it would add |
|---|---|
| **Follow-up reminders in `/hunt`** | start the summary with follow-ups due ("Zepto, applied 10 Dec") and optionally draft a short follow-up |
| **Weekly review** | applied this week, responses, and which sources / resume versions lead to interviews |
| **Email the CEO / CTO** (planned) | For a job you pick: find the company domain (free), look up founders / CEO / CTO with **Hunter domain-search** via Monid (≈ $0.025 per 10 people; targets by company size: founders / CTO up to ~200 people, engineering leaders above), **verify** the address (≈ $0.012), let Claude write a 110–150-word email from your real resume, and save it as a **Gmail draft** with the resume attached — never sent by the tool. Track drafted / sent / replied and one follow-up after 7 days in the workbook. Careers / HR inboxes are excluded. A first version (contacts table, Gmail drafts, tracking) was built and removed on 2026-12-17; see D-028 |
| **Visa-sponsorship jobs abroad** (discussed, parked) | for chosen countries (e.g. Germany, Netherlands, UK, UAE, Singapore), keep jobs that explicitly offer visa sponsorship / relocation and say nothing negative; flag them, full location points, pay shown converted; optional extra searches per country |
| **More job boards** | SmartRecruiters, Workable, Keka, Darwinbox adapters → more Indian companies directly |
| **Workday support** | wrap an existing Workday autofill tool behind the `apply/` interface |
| **Assisted filling for leftovers** | Claude in Chrome / Playwright MCP for dropdowns and custom questions, with you watching |
| **Optional LLM API scoring** | an `llm/` provider (e.g. OpenAI or Claude API) with batch pricing for fully automatic runs |
| **Live Google Sheet sync** | the tracker mirrored to a Sheet for phone access |
| **Notifications** | Telegram/email digest of the report and follow-ups due |
| **Web dashboard** | FastAPI + a small UI for triage, approvals and the tracker |
| **Outcome analytics** | which sources, scores and resume versions lead to interviews |
| **Interview prep** | STAR stories and likely questions generated from the job + your resume |
| **Opt-in per-job tailoring** | for dream companies only, constrained to approved bullet points |
| **Multi-user** | profiles per user, auth, and per-user Gmail access — needs real security review |

---

## 🗂️ Project structure

```
job-agent/
├── src/job_agent/
│   ├── cli.py              Typer CLI (all commands)
│   ├── config.py           settings from .env (validated)
│   ├── profile.py          profile schema + loader (targets, triage, prescore)
│   ├── facts.py            form-answer facts (unknown → ASK)
│   ├── models.py           Job model + status/source/level enums
│   ├── db.py               engine, sessions, naming conventions
│   ├── stacks.py           one name per technology (nodejs → node.js, golang → go)
│   ├── ui.py               terminal tables (rich)
│   ├── schedule.py         optional morning run (launchd), toggled in .env
│   ├── sources/            ats.py · jobspy_source.py · importer.py · gmail_alerts.py · monid.py · http.py · text.py
│   ├── pipeline/           discover.py · filters.py · prescore.py · pay.py · normalise.py · rawstore.py
│   ├── triage/score.py     the validated scoring contract
│   ├── resume/             render.py (HTML→PDF + checks) · versions.py (pick + cache)
│   ├── apply/              prep.py (apply) · form.py (fill) · answers.py (questions/answers files) · channel.py (how to apply) · voluntary.py (opt-in answers)
│   └── tracker/            models.py · repository.py · queries.py · report.py · excel.py
├── migrations/             Alembic migrations
├── tests/                  unit/ · integration/ · browser/ · fixtures/
├── scripts/                start.sh · jobs.sh (apply loop, no Claude) · verify_ats_boards.py · render_resume.py · wrap_report.py
├── config/                 profile examples (backend, data scientist) · facts.example.yaml · voluntary.example.yaml · resume.template.html
├── .claude/skills/         setup/ (guided setup) · hunt/ (daily scoring) · apply/ (apply loop) · update/ (after git pull) · deep-hunt/ (paid search)
├── project-context/        overview · architecture · decisions (D-001…) · conventions
├── docs/                   status · roadmap · research notes · session notes
├── CHANGELOG.md            what changed for users, with Action needed steps (read by /update)
├── docker-compose.yml      local PostgreSQL
└── pyproject.toml / uv.lock
```

Every significant choice is recorded with its reasoning in
[`project-context/decisions.md`](project-context/decisions.md).

---

## 🙏 Credits

- [JobSpy](https://github.com/speedyapply/JobSpy) (MIT) — job-site search
- [Playwright](https://playwright.dev/) — browser automation
- [SQLAlchemy](https://www.sqlalchemy.org/) + [Alembic](https://alembic.sqlalchemy.org/) — database and migrations
- [Typer](https://typer.tiangolo.com/), [Pydantic](https://docs.pydantic.dev/), [httpx](https://www.python-httpx.org/), [Rich](https://github.com/Textualize/rich) — CLI, validation, HTTP, terminal tables
- [openpyxl](https://openpyxl.readthedocs.io/) — the Excel tracker
- [Monid](https://monid.ai) (optional, paid) — Google Jobs search
- [pdfminer.six](https://github.com/pdfminer/pdfminer.six) and [pypdf](https://github.com/py-pdf/pypdf) — PDF checks
- Public job-board APIs of Greenhouse, Lever and Ashby

Released under the [MIT License](LICENSE).
