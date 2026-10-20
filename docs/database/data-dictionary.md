# Analytics Export Data Dictionary

Classification of every field visible through the analytics/export
boundary (`/admin/analytics/export/<dataset>.csv` and the read-only
services in `webapp/services/analytics.py`). The export allowlists are the
authority; anything not listed here is NOT exportable.

Classes:

- ANALYTICS-SAFE: fine for internal analysis and BI tooling.
- INTERNAL: contractor economics; never client-visible; fine for the
  owner's own analysis.
- CLIENT-SAFE: appears on client proposals already.
- SECURITY-SENSITIVE: never exportable, never leaves its table
  (password hashes, token digests, session state, email bodies,
  provider errors with potential internals). None of these appear in any
  export.

## jobs.csv

| Field | Class | Notes |
|---|---|---|
| public_id | ANALYTICS-SAFE | random identifier |
| name, client_name, site_zip | CLIENT-SAFE | appears on proposals |
| status | ANALYTICS-SAFE | lifecycle |
| created_at | ANALYTICS-SAFE | |

Excluded: owner_user_id (join to identity; analysis by job identity does
not need user rows).

## revisions.csv

| Field | Class | Notes |
|---|---|---|
| job_id, revision_number, reason, label, book_label, priced_on, created_at | ANALYTICS-SAFE | |
| direct_cost, price, total, cost_only, quality_score | INTERNAL | economics; owner analysis only |

Excluded: snapshot_json (full internal lineage; heavy and internal),
parent_revision_id (derivable from numbering).

## measurements.csv

| Field | Class |
|---|---|
| job_id, key, label, value, unit, source, method, captured_at, confidence, verification_status | ANALYTICS-SAFE (provenance is the point) |

Excluded: device_meta (free text; review before ever exporting),
capture_session_id (join internally if needed).

## actuals.csv

| Field | Class |
|---|---|
| job_id, kind, soc_code, sku, value, unit, recorded_on, note | INTERNAL |

Excluded: created_by_id, revision_id.

## price_book.csv

| Field | Class |
|---|---|
| sku, item, unit, cost, supplier, quoted_on, confidence, active | INTERNAL |

History lineage stays in-app (price_book_history is not exported yet;
export it deliberately if a BI need appears).

## capture_sessions.csv

| Field | Class | Notes |
|---|---|---|
| job_id, provider_id, provider_type, device_info, status, accepted_count, started_at, completed_at | ANALYTICS-SAFE | |

Excluded: error (may quote submitted payload fragments), client_ref
(client-chosen idempotency key), operator_user_id.

## Never exportable, anywhere

users (all columns), auth_tokens (all), messages (bodies),
email_events (bodies, provider errors), app_settings, job_settings,
work_items inputs, bid_revisions.snapshot_json.

## material_price_observations (added 2026-09-03)

Candidate/observed prices for price intelligence. Sensitivity:
internal-only (contractor economics; never exposed to the portal).
Nullable delivery_cost/fees/availability/location_zip are NAMED GAPS:
NULL means unknown, never zero or free. unit_price is Decimal-as-TEXT.
accepted_at/accepted_by_id record the explicit human acceptance that
copied the value into price_book through the history-snapshotting
service; unaccepted rows have no effect on estimating.
2026-09-03 addition: identity metadata (brand, model_number, upc,
pack_quantity, attributes_json), all optional, so two prices are only
matched to the same product on named evidence; matching suggests, a
human link confirms, and unlinked rows never enter comparison.

## provider_events (added 2026-09-03)

Append-only provider diagnostics (validation successes and categorized
failures). Sensitivity: internal-only. detail is sanitized and bounded;
API keys, headers, and account data can never appear here. Observation
raw_evidence_json/evidence_sha256 (same date) hold the allowlisted,
size-bounded provider snapshot and its fingerprint for auditing
normalization mismatches.
