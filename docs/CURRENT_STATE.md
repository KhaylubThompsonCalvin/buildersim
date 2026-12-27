# Current state (2026-12-27, paused by the owner)

Manors Bid (code name `buildersim`): apartment turnovers for small crews, from request to paid invoice.

| What | State |
|---|---|
| Live site | https://manors.ai, healthy on 2026-12-27; deployed `94a755a` (2026-12-27) |
| Deploys | Render, branch `feat/brother-pilot`, by hand. **Pushing or merging to that branch is a production step: owner only** |
| `master` | `94a755a`, same as the live site |
| Waiting for the next update | `fix/app-domain`: the app answers on app.manors.ai (a 400 error until deployed) |
| Tests | 884 pass (2 network tests are excluded by default) |
| Database | live and current at migration `c6e8a1b3d5f7` (table `draft_reviews`) |

## Shipped 2026-12-27 (PR #3)
- Business dates and times are Pacific (`BUILDERSIM_TIMEZONE`), including signature dates on invoices.
- The header names the company only; the product credit is at the page foot. Phone pages no longer scroll sideways.
- Dates read "Oct 17"; Today says "prices or rates missing"; job lines fit a phone.
- An open question from AI drafting blocks adding work; `flask ai-eval` scores the drafter; edits are recorded.

## Not verified
- AI drafting has not been scored against the real model (paid; owner runs `ai-eval`).
- Photo measuring accuracy (paused; needs the physical test in `docs/owner/photo-measure-physical-test.md`).
- Layout was checked in Chromium at 390 px and 1280 px, not on a physical phone.
