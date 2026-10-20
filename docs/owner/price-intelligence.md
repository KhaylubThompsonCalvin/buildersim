# Owner Guide: Price Intelligence

Status: software foundation COMPLETE and machine-tested (19 focused
tests, browser acceptance); live external providers remain owner-gated.
Open it from the Price Book page (admin only; customers get 403).

## What it is

A side-by-side view of your ACTIVE estimating price and every observed
CANDIDATE price for a material: supplier CSV imports, prices you
record by hand (a quote, a shelf price, a listing), and, later, live
provider data. An observation NEVER changes your estimating book by
existing. Only your explicit "Accept into Price Book" does, and that
runs through the same validated, history-snapshotting service as any
manual edit: full lineage, sealed estimates untouched, Reprice still
explicit.

## The comparison language (used exactly)

- NOT COMPARABLE: units differ with no verified conversion, or the
  observation is stale or expired. It is shown, with the reason, and
  excluded from every claim.
- UNIT-PRICE COMPARABLE: same unit, fresh, but delivery or fees are
  unknown. The strongest claim allowed is "Lowest observed comparable
  unit price". Never a best or landed price.
- LANDED-COST COMPARABLE: delivery AND fees are known. With a quantity
  entered, candidates rank by real landed total (unit x qty + delivery
  + fees). The ranking exists ONLY when every unit-comparable candidate
  has known delivery and fees; otherwise the blocker is named.

Example the system enforces: an observed $3.68 with unknown delivery
shows as "Lowest observed unit price: $3.68" plus "delivery
unresolved"; it can never be called the best landed price. A $3.68
candidate with $80 delivery correctly LOSES a landed comparison to a
$4.00 candidate with $10 delivery (tested).

Unknown values are named gaps (availability unknown, delivery
unresolved, fees unresolved); nothing is ever zero-filled.

## Sources and provider status

The Providers panel reports honestly: Internal book and Supplier CSV
are Active; Lowe's API is Not configured (owner onboarding/credential
required); 1build is Owner decision required (paid); RSMeans/benchmark
is Not configured and, if ever licensed, will only ever appear as a
reference cost, never a purchase price. Environment variable NAMES for
future configuration: BUILDERSIM_LOWES_CLIENT_ID,
BUILDERSIM_LOWES_CLIENT_SECRET, BUILDERSIM_1BUILD_API_KEY,
BUILDERSIM_BENCHMARK_LICENSE_KEY (values go in .env only, never in
chat or Git). Without credentials the adapters refuse to run; nothing
falls back to fake data.

Supplier CSV keeps its existing behavior (imports still write the book
directly with history); each priced row now ALSO appears here as an
accepted supplier_csv observation with its import timestamp, so the
book and the intelligence view tell one story.

## Provider validation harness

Price Intelligence, Provider validation: test an external provider
with a SMALL controlled sample before trusting it. Without credentials
every external provider honestly reports Not configured and no request
is made; the health panel shows configuration state, observation
coverage, and the last success/failure per provider (names and
categories only, never secrets). In development a clearly marked
SYNTHETIC fixture playback exercises the real parse/normalize pipeline
on bundled test data (labeled onebuild-synthetic everywhere; absent in
production). Onboarding runbook: docs/owner/1build-onboarding.md;
sample plan: docs/owner/material-provider-validation-sample.md.

## The price review journey

1. MATERIAL: what are we pricing? (pick it on the index)
2. CURRENT: what price is BuilderSim using now, and is it eligible?
3. ALTERNATIVES: what other credible observations exist? (candidates,
   with identity and provenance; matching for unlinked ones is in
   docs/owner/material-source-credibility.md)
4. COMPARE: what can actually be compared? (the three honest levels)
5. GAPS: what do we still not know? (named, never zero-filled)
6. DECIDE: keep the current price, or Accept a candidate.
7. RESULT: future estimates can use the new price; existing sealed
   estimates did not change.

Full lineage stays one click away ("Why this price?", source links);
the first view stays decision-and-action.

## Manual acceptance steps (owner)

1. Open Price book, click Price Intelligence; read the provider panel.
2. Record an observation you actually saw for an existing SKU with the
   delivery field EMPTY; open the SKU and confirm "delivery unresolved"
   appears and no landed ranking is offered.
3. Enter a quantity and confirm the landed comparison stays blocked
   with the blocker named.
4. Record a second observation with delivery and fees; confirm the
   landed ranking appears and ranks by total, not unit price.
5. Accept a candidate; confirm the book row updated, its history shows
   the prior value, and the observation is marked accepted.
6. Open a sealed revision and confirm it did not move; Reprice remains
   a button you have not pressed.
