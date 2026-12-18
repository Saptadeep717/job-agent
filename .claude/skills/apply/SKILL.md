---
name: apply
description: Guided apply loop for this repo — get jobs ready (start, fetch if stale, Gmail alerts), optionally score new ones, show one numbered list of open jobs (scored first, then by pre-score), and for each job ID the user picks prepare the resume, draft answers to company questions for approval, open and fill the form, and record it as applied when the user says done. Use when the user says /apply, "apply loop", "let's apply", "run the job-agent apply loop", or picks job IDs to apply to. Never submits anything; never runs the paid /deep-hunt.
---

# /apply — pick a job ID, apply, say "done"

The user picks; you prepare. **Never submit, never click Submit, never mark a job applied until
the user says they submitted** (D-006). Never run `fetch-deep` (paid, D-025). Never alter resume
content or invent facts; unknown facts → ask. Run commands from the repo root (`uv` may be at
`~/.local/bin/uv`). Keep messages short: the user is applying, not reading.

## 1. Get ready (once per session)
```
./scripts/start.sh                      # Docker, database, migrations (quiet if all is fine)
uv run job-agent daily                  # fetch if > 12 h old + Gmail alerts + tracker refresh
```
Report one line (e.g. "fetched 12 new · alerts: 5 new" or "fetch skipped (fresh)"). If Gmail says
the sign-in expired, tell the user to run `uv run job-agent gmail-login` and carry on.

Then ask once: **"Score new jobs first (Claude, top 20) or go straight to applying?"**
- Score → follow `.claude/skills/hunt/SKILL.md` sections 2–4 (pending → score → save-score)
  for the top 20, then continue here.
- Straight → continue; unscored jobs are listed by pre-score.

## 2. Show the list
```
uv run job-agent jobs --limit 30 --json
```
Show a compact numbered table: **ID** (the number they type), Score (or "pre NN" in dim/italics
for unscored), Company, Role, Location, How to apply ("Form — fill works" are the quick ones).
End with: *"Type a job ID to apply · `more` · `skip <ID>` · `done` when you've submitted ·
`stop`."* IDs never change, so a number always means the same job.

## 3. When the user types a job ID
1. `uv run job-agent apply <ID> --no-open` → resume copy + answers. Mention warnings (unscored,
   applied to this company recently) in one line.
2. **Form jobs** (how_to_apply starts with "Form"):
   - `uv run job-agent fill <ID> --dry-run` → reads the form headless and saves unanswered
     questions to `private/output/applications/job-<ID>/questions.yaml`.
   - If there are questions, draft answers exactly as in `.claude/skills/hunt/SKILL.md` →
     "Company-specific questions" (opinion from the job description; experience only from the
     resume files; unknown facts / legal declarations → ASK; never demographic questions or
     consent boxes). Show all drafts at once; on approval write `answers.yaml`. Skip optional
     questions that don't help.
   - If the form asks for a cover letter, offer one (hunt skill → "Cover letters").
   - Open the form for the user, in the background so you stay responsive:
     `uv run job-agent fill <ID> --no-prompt` (run_in_background). It fills facts + approved
     answers + uploads the resume, then waits until the user closes the form tab.
   - Tell the user: *"Chrome is open with the form filled. Check it, solve any CAPTCHA, click
     Submit yourself, then tell me `done` (or `done <reference id>`)."* Relay the fill report's
     "YOU" lines briefly (what they still need to do).
3. **Manual jobs** (LinkedIn, Naukri, job sites, company sites): `uv run job-agent apply <ID>`
   (opens the link and shows the resume file). Tell them which resume file to upload and the
   key answers (from the apply output). Never log in to or automate LinkedIn/Naukri (D-003).

## 4. When the user says "done" (or "submitted")
- `uv run job-agent done <ID> [--ref <reference>]` for the job they were on (ask which ID if
  unclear). Confirm in one line with the follow-up date, then show the list again (step 2,
  refreshed) or ask for the next ID.
- "not now" / "later" / "next": record nothing, move on.
- `skip <ID>`: `uv run job-agent skip <ID> --reason "<their reason, if given>"` (hidden, kept).
- `more`: list again with a larger `--limit`.
- `stop`: summarise (applied this session, follow-ups due) and end. The tracker
  (`private/output/job-tracker.xlsx`) is already up to date; `uv run job-agent open-tracker`
  opens it if the user wants.
