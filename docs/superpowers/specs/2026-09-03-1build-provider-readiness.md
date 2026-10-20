# 1build Provider Readiness (2026-09-03)

Research record plus the implemented validation contract. No account
created, no key used, no live request made, no prices invented.

## Research access honesty

- 1build.com (marketing site) was fetched and READ on 2026-09-03.
- docs.1build.com and the previously known developer-docs URLs did NOT
  resolve/load in this session, so API mechanics could not be
  re-verified today.
- developer.lowes.com renders a JavaScript portal that could not be
  read in this session (checked twice).

## Field classification

VERIFIED (from the live 1build site, 2026-09-03):
- 1build currently offers a developer API and an embeddable widget.
- Coverage: 68 million live construction costs across materials,
  labor, equipment, and assemblies; 3,000+ US counties; ~25,000 unique
  items and pre-built assemblies.
- Rates carry a unit of measure (site examples: lumber per linear
  foot, equipment per day).

INFERRED (from this project's prior sourced research, 2026-09-01; not
re-verifiable today):
- Keyed access with EXTERNAL (backend) vs EMBEDDED (client/widget) key
  concepts.
- Location-aware queries (ZIP/county) and source-type filtering
  (material vs labor vs equipment).
- A selected rate exposes value, unit of measure, and source metadata.

VERIFY AT ONBOARDING (not asserted anywhere in code or docs as fact):
- Exact protocol (REST vs GraphQL), endpoint paths, request shapes.
- Exact field names (the adapter's ONEBUILD_FIELD_MAP in
  webapp/services/provider_ingest.py is the ONE place to correct).
- Pagination, rate limits, sandbox/test environment, contract terms.
- Whether material-specific identifiers (UPC/model) are exposed.

## Implemented validation contract (provider-neutral)

RAW RESPONSE -> PARSE (named errors, labor filtered, duplicates and
priceless items skipped) -> NORMALIZED CANDIDATE (verified unit aliases
only, no conversion; unknown units kept verbatim with a warning) ->
IDENTITY EVIDENCE (brand/model/UPC/pack + sanitized allowlisted raw
snapshot with SHA-256, bounded to 8KB, no headers/tokens/account data
ever) -> COMPARABILITY (existing three-level engine) -> NAMED GAPS ->
HUMAN REVIEW (validation harness) -> OPTIONAL LINK (explicit click) ->
OPTIONAL ACCEPT (existing history-snapshotting book path).

Failure honesty: not_configured / malformed / empty / normalization
failures become named ProviderEvent rows and on-screen reasons; they
never create zeros, never auto-confirm identity, never touch the book,
never crash the page.

## Backend API vs embedded widget

Recommendation unchanged and strengthened: BACKEND API. Every rate
becomes a normalized MaterialPriceObservation with raw evidence and a
fingerprint; keys stay server-side in .env; the admin UX stays our
minimal validation harness. The widget would bypass observation
storage, put keys client-side, and break traceability. Final call
remains the owner's.

## Decision framework (for the owner, later; not decided here)

TRIAL 1BUILD IF: identity metadata is sufficient to match confidently;
local price coverage includes the owner's market; freshness beats the
supplier CSV cadence; units normalize through verified aliases without
repeated verbatim-kept surprises; the comparison adds value beyond
supplier CSV evidence.

DO NOT ADOPT YET IF: product identity stays too vague to match;
units are repeatedly ambiguous; rates lack useful source/location
context; coverage is weak for the owner's materials; supplier CSV
already provides better evidence; cost or contract terms do not
justify the value.

## Lowe's status

Unchanged: OWNER ONBOARDING/CREDENTIAL REQUIRED; capabilities VERIFY
AT ONBOARDING; the same provider-neutral pipeline and harness will
serve it (its adapter needs only a field map and request layer once
docs are readable at onboarding).
