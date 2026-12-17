---
name: deep-hunt
description: PAID, optional deep job hunt through Monid (Google Jobs: LinkedIn, Instahyre, Cutshort, Wellfound, company career pages) — fetch once with `job-agent fetch-deep` (skipped if it already ran in the last 12 h, so it is never charged twice), then score only those jobs with the /hunt rubric and show the best. Use ONLY when the user says /deep-hunt (formerly /monid) or explicitly asks for a deep or paid search; never as part of /hunt. Optional argument: number of jobs to score (default 15), "all-cities".
---

# /deep-hunt

Monid costs real money (about $0.003 per run with defaults). Run it only because the user asked
for it in this message, never on your own and never from /hunt (D-025). Everything after the
fetch is the same as /hunt: scores rank jobs, they never remove them; never apply or submit;
never edit resume content or invent facts. uv lives at `~/.local/bin/uv` if `uv` is not on PATH.

## 1. Fetch (once)
```
uv run job-agent fetch-deep --if-stale 12 --show 0
```
- Add `--all-cities` only if the user asked for it (searches every target city: ~5x the calls).
- "skipped Monid" means it ran within 12 h — nothing is charged; go straight to scoring. Use
  `--force` only if the user explicitly asks for a fresh paid fetch.
- `MONID_API_KEY is not set` → tell the user Monid is optional and how to add a key
  (README, "Monid (optional, paid)"); stop.
- "balance is empty" / "stopped early" → report it; score whatever was saved. The free path
  (`fetch`, /hunt) is unaffected.
Report in one line: calls, cost, balance, fetched / passed / new.

## 2. Load the ground truth
Exactly as /hunt step 2: the resume files in `private/profile.yaml` (`resumes.versions`) are the
only source of what the candidate has; `targets` and `triage` from the profile;
`private/triage_notes.md` if it exists.

## 3. Get only the Monid jobs
```
uv run job-agent pending --source monid --limit <N> --json
```

## 4. Score
Use the rubric, blockers, JSON format and `save-score` command from
`.claude/skills/hunt/SKILL.md` step 4 — unchanged. Google Jobs descriptions can be short or
cut off: score what is there and say "partial description" in the reasoning when that matters.
Staffing agencies and reposts score normally (the pre-score already penalises agencies).

## 5. Summary for the user
1. One line: Monid cost and balance, N scored, M Monid jobs still pending.
2. Table sorted by score: `#id | company | role | score | level | posted via | top gap`.
3. **Top 5** with the apply route:
   - `apply_url` set (company form or careers page) → `job-agent apply <id>`, then
     `job-agent fill <id>` works for Greenhouse/Lever/Ashby links; other company sites are filled
     by the user.
   - no `apply_url` (LinkedIn, Instahyre, Shine, …) → `job-agent apply <id>` prepares the resume
     and opens the listing; the user applies there (never automated, D-003).
4. Low/blocked jobs in one line each.

## 6. Applying
Same as /hunt step 6 (`apply`, `fill`, `done`; Applied only after the user confirms).
