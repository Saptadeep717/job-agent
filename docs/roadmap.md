# Roadmap

Updated 2026-12-18. **v1 is complete.** Dates are targets.

## v1 (done, 2026-12-16 → 2026-12-18)
| # | Step | Status |
|---|---|---|
| 1 | Profile + verified company list | ✅ |
| 2 | Discovery: ATS boards + JobSpy, dedupe, save | ✅ |
| 3 | Raw snapshot, rule filters, pre-score, `refilter` | ✅ |
| 4 | `/hunt` scoring (`pending`, `save-score`, `show`, `gaps`) | ✅ |
| 5 | Resume pick + apply prep (`apply`, `done`, `skip`, `mark`, `tracker`) | ✅ |
| 6 | Alert emails: Gmail API (read-only, D-031); `import` for pasted links | ✅ |
| 7 | Reports, Excel tracker (auto-refresh, By day, Applications), CSV | ✅ |
| 8 | `fill`: Greenhouse/Lever/Ashby form filling, never submits | ✅ |
| 9 | Extras built in v1: Monid `/deep-hunt` (paid, optional), pay rule in any currency + boost, worldwide-remote roles, retries/backoff, structured logs, CI with PostgreSQL, `daily` + schedule toggle, closed postings, README + getting-started guide | ✅ |
| — | First commit | user |

## Next (proposed, not started — user to choose)
| Idea | Notes |
|---|---|
| Follow-up reminders in `/hunt` | start the summary with follow-ups due; optionally draft a short follow-up message |
| Interview prep | when a job is marked `interview`, likely questions + STAR stories from the job + real resume |
| Weekly review | applied, responses, which sources / resume versions lead to interviews |
| Email the CEO / CTO | design in D-028 (Hunter via Monid, Gmail drafts, never auto-send); v1 code archived |
| Visa-sponsorship jobs abroad | chosen countries, explicit sponsorship only (parked) |
| Go messaging side project (early Jan 2027) | makes Go roles a real match |
| Later | Workday support, web dashboard (FastAPI), notifications, stale-job detection for search sources |
