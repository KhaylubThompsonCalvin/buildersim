# Market index attribution (2026-10-14): credit the publisher wherever an observation is shown

Branch `feat/market-index-attribution`, from `feat/market-index-context` at `eb0137f` (the owner's
checkout and every other branch untouched). Source of the requirement: Business Research
Orchestrator run `manors-20261014-51e7af` (vault note "Business Research Orchestrator - Manors.ai
Proof of Concept"), recommendation R1, findings F6, F7, F9, F10. Implemented by Claude as the
mission's "small, well-supported improvement" (AI-completed; Learning Debt below). It is the
smallest slice of R1; the "Basis of estimate" section of R1 stays a proposal.

## Evidence (public pages read through the research pipeline on 2026-10-14; URL, time, SHA-256 in the run's evidence index)
- VERIFIED: FRED's legal notice says data shown in reports to clients should credit FRED and the original source (https://fred.stlouisfed.org/legal/).
- VERIFIED: BLS states that everything it publishes is in the public domain except noted photographs and illustrations (https://www.bls.gov/bls/linksite.htm).
- CLOSED 2026-10-14 (was GAP F10): the FRED series page for WPUSI012011 carries the label "Public Domain: Citation Requested"; FRED's legal notice allows such series in reports to clients with attribution, example "Source: BLS via FRED" (orchestrator run manors-20261014-c4b399, findings F7 and F9). The attribution line above meets that. Whether the index ever faces a customer remains the owner's product decision.

## Requirements and how each is met
| ID | Requirement | Implementation | Tests (`tests/test_market_attribution.py`) |
|---|---|---|---|
| A1 | Wherever an imported observation is displayed (estimate note, lineage page, market index page) one line names FRED (Federal Reserve Bank of St. Louis), the original source (U.S. Bureau of Labor Statistics) and the series id | `webapp/services/market_index.py: attribution(series_id)`; `MarketContext.attribution`; `status()["attribution"]`; one line in `estimate.html` (inside the market-context note), `lineage.html` (under the lineage table), `market_index.html` (under the import facts) | 2 |
| A2 | The attribution is a server-side constant per series; no form or setting can remove or alter it | a function over the `SERIES` registry; no model column, no setting, no template variable other than the context objects | 1 |
| A3 | It renders only when observations exist, and nothing about it reaches the customer proposal | the three places already render only with observations (`job_context` returns None otherwise; `status().count`); the proposal serializer is untouched | 2 (one shared with A1) |

No migration. No change to prices, totals, sealed revisions, the pricing engine, or the proposal. 4 new tests; the whole suite stays green (count in the commit message).

## Deliberate limits
- Office-only, as before: the customer proposal never shows the index or the credit line.
- The wording is fixed in code on purpose; translating or restyling it is a code change with a test.
- The FRED series label is now known (see Evidence); this change still does not make the index customer-facing.

## Learning Debt (AI-completed; not evidence of the owner's independent skill)
| ID | What Claude built | Repay by |
|---|---|---|
| LD-MA-1 | `attribution()` and its wiring into two context objects | explain why it is a function over `SERIES` and not a settings row, then add a second series' attribution from its own page with a test first |
| LD-MA-2 | the three template lines | trace `market_context(j)` from `webapp/__init__.py` to `estimate.html` with hints, and say where the line would go on a new page |
