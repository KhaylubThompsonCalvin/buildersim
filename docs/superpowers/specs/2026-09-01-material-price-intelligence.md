# Material Price Intelligence: Research and Architecture

Dated 2026-09-01. Research and design ONLY, except where noted (supplier
CSV import, which this phase implements because it is provider-neutral,
free, and already half-promised by the UI). No paid service is activated;
no website is scraped.

## The question

Should Manors.ai eventually find the best material prices from the
internet, and how would that work without breaking the trust model?

## Provider landscape (verified 2026-09-01)

- **1build** positions itself as the API for live construction cost data:
  tens of millions of material/labor/equipment costs with per-county
  granularity, queryable via GraphQL, API-key gated, commercial. The
  BuilderSim engine already ships a stubbed OneBuildProvider behind the
  standard provider interface, so activation is a contained integration.
  Cost and current terms require contacting them. Sources:
  [1build.com](https://www.1build.com/),
  [CostCertified press release](https://www.prnewswire.com/news-releases/costcertified-taps-1builds-live-construction-data-api-to-power-autocost-301892139.html),
  [Buildxact partnership](https://www.buildxact.com/us/news_media/residential-contractors-access-first-real-time-pricing-data-tool-with-1build-and-buildxact-partnership/).
- **Big-box retailers**: Home Depot offers NO official public pricing
  API; the ecosystem around it is third-party scrapers (Apify, SerpApi,
  Unwrangle) whose use sits on shaky terms-of-service ground. Lowe's runs
  an Azure API developer portal, but nothing found indicates a public
  product-pricing API for outside developers; it reads as
  partner/supplier infrastructure. Sources:
  [Apify Home Depot API](https://apify.com/api/home-depot-api),
  [SerpApi Home Depot](https://serpapi.com/home-depot-search-api),
  [Lowe's API portal](https://portal.apim.lowes.com/).
- **Distributor/supplier feeds**: lumberyards and supply houses commonly
  provide account-holder price sheets as CSV/Excel exports or emailed
  quotes. No standard API, but the data is contractually clean and
  location-true (it is YOUR negotiated price).
- **Owner-entered quotes**: already first-class in the Price Book
  (supplier, quote date, confidence).

## Decision matrix

| Source | API | Geographic | SKU-level | Inventory | Commercial use | Auth | Cost | Reliability | Effort | Risks | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Supplier CSV/catalog import | file | your suppliers = your market | yes | no | clean (your data) | none | free | high | LOW (built this phase) | format drift per supplier | RECOMMENDED TO TEST |
| Owner-entered quotes | UI | exact | yes | manual | clean | session | free | high | done | manual effort | RECOMMENDED TO TEST (in use) |
| 1build | GraphQL | per-county | yes (25k+ items claimed) | n/a | licensed | API key | paid, quote-based | vendor-dependent | MEDIUM (stub exists) | cost, vendor lock, coverage vs your suppliers | OWNER DECISION REQUIRED |
| Emailed quote ingestion (parse supplier quote PDFs/emails) | none | exact | yes | no | clean | n/a | free-ish | medium | HIGH (parsing) | extraction errors feeding prices | PROMISING (post-v1) |
| Lowe's partner APIs | portal exists | unknown | unknown | unknown | unknown terms | partner | unknown | unknown | unknown | partner-gated | PROMISING (investigate terms only) |
| Retailer scraping (Apify/SerpApi/etc.) | third-party | yes | yes | sometimes | terms-of-service risk | paid keys | paid | brittle | MEDIUM | ToS violation, silent breakage, wrong local pricing | NOT SUITABLE |

## What "best price" actually means (the model)

Cheapest displayed unit price is NOT best price. A defensible comparison
normalizes each candidate to **landed cost per required quantity**:

```
needed_qty            from the takeoff (waste already applied)
package_qty           how the source sells it (each, 16ft stick, bunk)
purchase_units        ceil(needed_qty / package_qty)  (you buy whole packages)
base_cost             purchase_units x package_price
+ shipping/freight    ONLY if quoted; otherwise a NAMED GAP
+ tax                 ONLY if the jurisdiction rule is known; else NAMED GAP
availability          in stock / lead time, when the source provides it
as_of + confidence    every candidate is a full PriceRef, nothing less
```

Two candidates are comparable ONLY when their known-cost components
match; otherwise the comparison view must say "comparable on materials
only; freight unknown for supplier B" rather than silently ranking
incomplete totals. Never invent a freight, tax, or availability figure.

## Architecture (extends what exists; nothing replaced)

```
MaterialPriceProvider (per source)      <- engine's existing provider protocol
      -> PriceRef candidates (source, as_of, confidence, package info)
      -> normalization to landed cost per required quantity
      -> eligibility (active, confirmed, in-window)
      -> comparison view with NAMED gaps per candidate
      -> CONTRACTOR SELECTS a candidate (never automatic)
      -> Price Book update (history snapshots the old value, as today)
      -> future pricing / explicit Reprice pick it up (as today)
```

Rules the design commits to:

- The Price Book remains the single source of truth for pricing; internet
  candidates are advice, never silent overwrites.
- Every candidate used in a comparison is retained with full lineage
  (source, date, package terms) so "why did I pick this" is answerable.
- Selection is a human action, exactly like measurement confirmation:
  same trust gate, different domain.

## Implemented this phase

Supplier CSV import into the Price Book: the same column format the seed
books use (sku,item,unit,cost,supplier,quoted_on,confidence), validated
row by row through the existing price book service (so history lineage
and confirmed/seed rules hold), with a database backup taken before any
import (the long-standing backup-before-import rule), and a per-row
result report (created/updated/rejected with reasons). This is the
free, terms-clean 80% of "get supplier prices in fast".

## Not implemented, and why

- 1build activation: OWNER CREDENTIAL REQUIRED and OWNER DECISION
  REQUIRED (paid; whether county averages beat your negotiated supplier
  prices is a business call).
- Retailer scraping: NOT SUITABLE (terms risk, brittleness, and local
  price mismatch would poison the book with confident-looking wrong
  numbers, the exact failure this product exists to prevent).
- Quote-email parsing: PROMISING for post-v1; extraction errors feeding
  a price book need their own verification gate design.
