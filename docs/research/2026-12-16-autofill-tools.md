# Existing autofill & resume-tailoring tools
Date: 2026-12-16 · Status: Accepted

## Problem
Filling ATS application forms (especially Workday) and tailoring resumes are large efforts; check what already exists.

## Options considered
| Tool | What it does | Licence | Assessment |
|---|---|---|---|
| Simplify Copilot | Browser extension autofill for Workday, Greenhouse, Lever, iCIMS, Taleo, SmartRecruiters (vendor claims 100+ portals); not LinkedIn Easy Apply | Proprietary, free | Usable immediately for manual applies |
| workday-autofill | Python + Playwright; Workday/Lever/Greenhouse; stops before Submit; asks each new question once | Check repo | New (v0.5.0); candidate for Workday adapter — test before relying |
| universal-job-autofill | Chrome extension; Workday/Greenhouse/Lever/Ashby field detection | MIT | Base for a later extension |
| job-autofill-extension (ritsth) | Chrome extension + AI answers/cover letters | MIT | Reference |
| AutoApply (Faisal-Fayaz) | Extension + FastAPI backend + dashboard | Check repo | Architecture reference |
| Resume-Matcher | ATS-style resume vs JD analysis | Apache 2.0 | Optional second-opinion check |
| AIHawk | Automated LinkedIn Easy Apply bot | Check repo | **Rejected** — conflicts with D-003/D-004 (account risk); reported to break on LinkedIn changes |

## Build vs buy vs integrate
- Build: Greenhouse/Lever/Ashby handlers (consistent forms; core portfolio value).
- Integrate: Workday via workday-autofill or Simplify, behind our `apply/` interface.
- Reject: logged-in LinkedIn automation.

## Sources
- [Simplify Copilot](https://simplify.jobs/copilot)
- [workday-autofill](https://github.com/HarshadLambate/workday-autofill) · [PyPI](https://pypi.org/project/workday-autofill/)
- [universal-job-autofill](https://github.com/hejazi-zarkawi/universal-job-autofill)
- [job-autofill-extension](https://github.com/ritsth/job-autofill-extension)
- [AutoApply](https://github.com/Faisal-Fayaz/autoapply)
- [Resume-Matcher](https://github.com/srbhr/Resume-Matcher)
- [AI Hawk review (2026)](https://applyghost.com/blog/ai-hawk-review) — ApplyGhost blog
