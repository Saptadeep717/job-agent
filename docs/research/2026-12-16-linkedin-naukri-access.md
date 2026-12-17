# LinkedIn & Naukri access
Date: 2026-12-16 · Status: Accepted

## Problem & requirements
Discover new LinkedIn/Naukri postings daily without risking the candidate's accounts.

## Options considered
| Option | Account risk | Reliability | Notes |
|---|---|---|---|
| Playwright with logged-in Chrome profile | High | Medium | Violates ToS; detectable; account restriction risk |
| Logged-out guest endpoints (LinkedIn `jobs-guest`), Naukri internal `jobapi/v3/search` | None (no account) | Medium | Undocumented; LinkedIn returns 429 on bursts; Naukri behind Akamai bot protection |
| Job-alert emails via Gmail API | None | High | Personalised by the platform; needs a second request for full JD |

## Recommendation
Combine job-alert emails (baseline) with logged-out search via JobSpy (coverage + descriptions). Low volume, delays, no proxies; skip a source for the day if blocked.

## Trade-offs & risks
- Logged-out endpoints are undocumented and may change or block; the email path is the fallback.
- Scraping public pages remains a ToS grey area (hiQ v. LinkedIn: scraping public data was held not to be a CFAA violation, but hiQ was found to have breached LinkedIn's user agreement). Personal low-volume use only; not suitable for a multi-user product.
- Interpretation, not legal advice.

## Sources
- [How to Scrape LinkedIn Job Listings in 2026: Public Data Without Login](https://dev.to/agenthustler/how-to-scrape-linkedin-job-listings-in-2026-public-data-without-login-5094) — DEV Community, 2026 — guest endpoint behaviour
- [How to Scrape LinkedIn Jobs With Python (Tested 2026)](https://linkedinscraperapi.com/blog/how-to-scrape-linkedin-jobs) — vendor blog, 2026 — pagination/rate-limit notes (treat with caution)
- [Naukri API: Access India's Largest Job Board From Python](https://themineworks.com/blog/naukri-api-job-data-india/) — no official API; Akamai protection
- [Naukri scraper gist](https://gist.github.com/arv-anshul/ea66e7e9601777387ae898c96947eaa5) — example use of `jobapi/v3/search`
- [hiQ Labs v. LinkedIn](https://en.wikipedia.com/wiki/HiQ_Labs_v._LinkedIn) — Wikipedia — case history
- [What Recent Rulings in hiQ v. LinkedIn Say About Scraping](https://www.fbm.com/business-litigation/publications/what-recent-rulings-in-hiq-v-linkedin-and-other-cases-say-about-the-legality-of-data-scraping/) — Farella Braun + Martel
- [LinkedIn's War Against Bot Scrapers Ramps Up](https://news.bloomberglaw.com/artificial-intelligence/linkedins-war-against-bot-scrapers-ramps-up-as-ai-gets-smarter) — Bloomberg Law
