# Preliminary index values in the market context (2026-10-14)

Branch `feat/market-index-preliminary`, from `feat/market-index-attribution` at `e844a2e`, created by the
Business Research Orchestrator v1.1 (run `manors-20261014-c4b399`, stage 8, in the worktree
`C:\Users\Admin\Projects\_worktrees\buildersim-manors-20261014-c4b399`; baseline 570 of 570). Implemented in a
Claude Code session from the run's engineering brief (AI-completed; Learning Debt below). Display only.

## Evidence (public pages read through the orchestrator on 2026-10-14; URL, time, SHA-256 in the run's evidence index)
- VERIFIED (F1): "PPI data are subject to monthly revisions up to 4 months after initial publication"; "The version of any PPI published 4 months after its initial publication is considered final" (https://www.bls.gov/ppi/publications/price-adjustment-guide-for-contracting-parties.htm).
- VERIFIED (F2): "All data are subject to revision up to 4 months after initially published"; "p - preliminary" (https://www.bls.gov/ppi/).
- INFERRED (F3): the four most recent monthly values in any imported file are still preliminary; the product showed them as plain numbers.
- HYPOTHESIS (F12): contractors trust a market signal more when it names its preliminary months. Untested (P1).

## Requirements and how each is met
| ID | Requirement | Implementation | Tests (`tests/test_market_preliminary.py`) |
|---|---|---|---|
| P1 | The four most recent observations are preliminary, older ones final, from the data alone | `engine/market_index.py: PRELIMINARY_MONTHS = 4`, `preliminary_months(points)` | 2 |
| P2 | A drift that touches a preliminary month says so | `IndexDrift.preliminary`; the label ends with ", preliminary" (lineage column) | 2 |
| P3 | The estimate note and the market index page name the preliminary months and the rule | `MarketContext.preliminary`, `status()["preliminary"]`, `month_range()`; one sentence in `estimate.html`, one line in `market_index.html` | 2 |
| P4 | A revised import updates the value; the labels follow | no new code: `import_csv` already updates changed values; test proves the window moves | 1 |
| P5 | Display only | no change to pricing, totals, revisions, or the proposal serializer | 1 |

Whole suite: 578 passed (570 before, 8 new). No migration.

## Before and after (rendered by the repo's own test fixtures)
- Before: "latest Aug 2026 = 375.908. Since the oldest material quote (Aug 2026) the index moved 0.0%."
- After: "latest Aug 2026 = 375.908 (preliminary). ... May 2026 to Aug 2026 are preliminary: BLS revises these values for up to 4 months after first publication, so the change can move after the next import."
- Market index page, after: "Preliminary: May 2026 to Aug 2026. BLS revises PPI values for up to 4 months after first publication; import a newer file to pick up the revisions."

## Deliberate limits
- The rule counts months in the imported file, not calendar time: a file left unrefreshed keeps its last four months marked preliminary, which is true of the values it holds.
- Rebasing (the guide's guideline 8) is not handled; the display compares values within one file, so it is unaffected.

## Learning Debt (AI-completed; not evidence of the owner's independent skill)
| ID | What Claude built | Repay by |
|---|---|---|
| LD-MP-1 | `preliminary_months` and the `IndexDrift.preliminary` flag | explain why the rule uses the file's last four months and not today's date; then add a test for a file with a gap month |
| LD-MP-2 | the service and template wiring | trace `status()` to `market_index.html` with hints and add the preliminary marker to one more place yourself |
