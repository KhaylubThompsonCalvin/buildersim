# Price Intelligence Foundation (2026-09-03)

Design record plus external-provider readiness. Live integrations stay
owner-gated; nothing here registered, purchased, scraped, or fetched
live prices.

## Architecture shipped

- `material_price_observations` (migration 082ce88af0bc on
  7f049272cc40): append-only candidate prices with Decimal-as-TEXT
  money and NULL-as-named-gap semantics (missing delivery is UNKNOWN,
  never free shipping). Acceptance stamps accepted_at/by and writes
  price_book through the existing history-snapshotting service.
- `webapp/services/price_intel.py`: validation, deterministic
  classification (NOT COMPARABLE / UNIT-PRICE COMPARABLE / LANDED-COST
  COMPARABLE), honest ranking (landed only with quantity plus known
  delivery+fees for every candidate), delta analytics from real stored
  values only.
- `webapp/services/price_providers.py`: provider boundary. External
  adapters are stubs that report honest status and raise
  ProviderNotConfigured on use; no fake prices exist outside clearly
  synthetic test fixtures.
- Admin-only routes/templates under /price-intelligence; CSV import
  additionally records accepted supplier_csv observations.

## Lowe's readiness (research note, 2026-09-03)

Verified today: developer.lowes.com exists but serves a
JavaScript-rendered portal whose content could not be read in this
session, so capability specifics are NOT recorded here as fact. Known
from the platform's public positioning: partner-oriented APIs around
product catalog, pricing, availability, promotions, and inventory.
Everything else is VERIFY AT ONBOARDING: authentication scheme,
partner-approval process, store/location parameters, rate limits, and
exact response fields. Adapter needs, whatever the API shape: product
identifier, description, unit price, unit of measure, store/ZIP
context, availability, and a timestamp; those map 1:1 onto
MaterialPriceObservation. Status: LOWE'S LIVE INTEGRATION = OWNER
ONBOARDING/CREDENTIAL REQUIRED.

## 1build readiness (research note, 2026-09-03)

The previously documented research (2026-09-01 material price
intelligence spec) stands: location-aware material/labor/equipment
cost data via API and widget, keyed access, paid service. The
developer docs URL used earlier did not resolve today, so specifics
(external vs embedded keys, current endpoint shapes) are VERIFY AT
ONBOARDING rather than restated as current fact. A returned rate with
value, unit of measure, source, and location maps directly onto
MaterialPriceObservation with provider onebuild. Status: 1BUILD LIVE
INTEGRATION = OWNER DECISION/CREDENTIAL REQUIRED.

## Benchmark data (RSMeans / similar)

A benchmark differs in KIND from a retailer or supplier observation:
it is a modeled reference cost, not something purchasable at that
number. The provider panel and any future rendering must label it
"Market benchmark" / "Reference cost" and never "available for
purchase at $X". No licensed dataset may be copied into this repo.
Status: NOT CONFIGURED.

## Deliberately not built

Unit-conversion guessing (differing UOMs stay NOT COMPARABLE until a
verified conversion rule ships), trend charts from sparse points,
forecasts, scraping of any kind, and any automatic book mutation.
