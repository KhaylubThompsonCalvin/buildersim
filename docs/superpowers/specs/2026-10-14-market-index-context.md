# Market index context (2026-10-14): how far the market moved since a price was quoted

Branch `feat/market-index-context` (from `feat/tier1-estimating` at 88e1243). Owner-directed
("execute the highest-value feasible improvement and verify it", 2026-10-14); Claude-built,
so every part is Learning Debt below.

## Where it came from (research to product)
The overnight research mission (vault: `2026-10-14 - Manors Research Findings`) captured the
FRED page for BLS series WPUSI012011, "Producer Price Index by Commodity: Special Indexes:
Construction Materials" (index 1982 = 100, not seasonally adjusted, monthly since 1947,
Aug 2026 = 375.908, source BLS). The FRED CSV download read on 2026-10-14 ends with the same
value, so the number is cross-verified. The repo already had the idea half-built: the
`BlsPpiEscalator` (engine/providers/bls_ppi.py) can scale a cost by this kind of index but is
not wired in, and the repo's own spec says the engine does not forecast or mutate the book.
The estimate also showed a line's confidence but not its date. So the smallest honest step is
context, not escalation: show how far the index moved since each quote, change nothing.

Evidence labels: the series, its values, and the FRED CSV format are VERIFIED; the claim that a
contractor wants this on the estimate is a HYPOTHESIS (no interviews yet; P1 is a GAP); FRED's
redistribution terms are a GAP (the import is a file the owner downloads, nothing is fetched by
the product, and the page tells the owner to check the terms before sharing).

## Requirements and how each is met
| Req | Statement | Met by | Test |
|---|---|---|---|
| M1 | Import a published index from a FRED CSV with full provenance; idempotent; bad input refused | `engine/market_index.py parse_fred_csv`, `webapp/services/market_index.py import_csv`, table `market_index_observations` (migration `d8f1a2b3c4e5`) | `test_import_keeps_provenance_and_is_idempotent`, `test_parse_fred_csv_*`, `test_import_refuses_*` |
| M2 | Each material line shows the index change from its quote month to the latest observation, series and months named; a month the index does not cover is a named gap | `engine/market_index.py drift`, `job_context`, estimate note, lineage column "Market since quote" | `test_drift_*`, `test_estimate_shows_the_index_change_since_the_quote_month`, `test_a_quote_older_than_the_index_shows_a_gap_not_a_number` |
| M3 | Display only: no price, total, or sealed revision changes; nothing reaches the customer proposal | the service writes no PriceRef or book row; the proposal allowlist serializer is untouched | same estimate test (total unchanged), `test_the_customer_proposal_never_mentions_the_index` |
| M4 | The owner CLI imports the file so a scheduled download can feed it | `flask --app webapp market-index-import --file <csv>` | `test_cli_imports_the_file` |

Pages: `/price-book/market-index` (status, import), the estimate (one "Market context" note
under the price-update note, only when observations exist), `/jobs/<slug>/lineage` (one column).
A backup is taken before every import, fail-closed, like the supplier CSV import.

## Data change (migration `d8f1a2b3c4e5`, additive and reversible)
One table, `market_index_observations` (series_id, observation_date, value as TEXT, source,
source_url, file_name, file_sha256, imported_by_id, imported_at; unique series + date). The
downgrade drops exactly it. The schema-drift and up-and-down tests cover it; `EXPECTED_TABLES`
in tests/test_db_foundation.py lists it.

## Deliberate limits
- **No escalation.** The escalator stays unwired. Applying an index to a price is a pricing
  decision with its own confidence rules; this change gives the contractor the fact and leaves the
  decision to a re-quote or an explicit Reprice.
- **One series.** `SERIES` in the service names what the product can read; a CSV for anything
  else is refused. Labor (OEWS) and regional indexes are candidates, not built.
- **Material lines only.** The series describes construction materials; labor lines show a dash.
- **No fetching by the product.** The file comes from the owner (download, or the n8n dev
  workflow "Market index fetch" writing it to a folder the owner then imports).
- **No charts, no forecasts** (the 2026-09-03 spec's "deliberately not built" list still holds).

## Verification (2026-10-14)
`python -m pytest -q`: whole suite green after the change (17 new tests in
tests/test_market_index.py; the first run failed for the right reason, module missing). The
demo job deck-ngo shows "Market context ... Aug 2026 = 375.908" and, after a June re-quote,
"+1.9% since Jun 2026" on the lineage page; a Nov 2025 quote shows "no index observation for
Nov 2025 (gap)".

## Learning Debt (AI-completed; not evidence of the owner's independent skill)
| ID | What Claude built | Repay by |
|---|---|---|
| LD-MI-1 | `engine/market_index.py` (drift arithmetic, FRED parser) | rebuild `drift` from its three tests without reading it; explain why the quote month, not the quote day, is the key |
| LD-MI-2 | `services/market_index.py` (import with provenance, status, job context) | trace one import from the form to the row; then add a second series (OEWS wages) yourself, tests first |
| LD-MI-3 | migration `d8f1a2b3c4e5` | write the downgrade for a one-table change yourself and run the drift test |
| LD-MI-4 | the estimate note, lineage column, market-index page | explain in two minutes why this is context and not a price, and where the proposal allowlist stops it |
| LD-MI-5 | the CLI command | call it from the n8n fetch workflow's output folder and record what happened |
