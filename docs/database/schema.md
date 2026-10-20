# BuilderSim Database Schema

Canonical documentation of the application database. Generated from the
Alembic-migrated schema and kept current with it: the test
`tests/test_db_foundation.py::test_models_match_migrations_no_drift` fails
whenever models and migrations disagree, and this file is regenerated
alongside schema changes.

## Purpose and location

- Purpose: durable storage for the Manors.ai BuilderSim application
  foundation: identity and authentication, admin-to-user communication,
  jobs, measurement provenance, immutable estimating history, pricing
  data, and the actuals boundary.
- Engine: SQLite via SQLAlchemy 2.x. File:
  `instance/buildersim.sqlite` (relative to the repository; override with
  the `BUILDERSIM_DATABASE` environment variable).
- Schema versioning: Alembic (`webapp/migrations/`). `create_all` is never
  used to manage the production schema.
- Foreign keys: PRAGMA-enforced on every connection (`webapp/db.py`).
- Money and exact decimals: stored as TEXT (stringified Decimal), never
  REAL, so the engine's Decimal discipline survives storage.

## Security-sensitive fields

- `users.password_hash`: Argon2id hash ONLY. Plain passwords never exist in
  the database, code, fixtures, or logs.
- `auth_tokens.token_hash`: SHA-256 digest of a one-time token. The raw
  bearer token is never stored; a database read cannot mint a working link.
- No column anywhere stores provider API credentials, SMTP passwords, or
  the Flask secret key. Provider credentials live in environment variables;
  the dev secret key lives in `instance/secret_key` (gitignored).

## Mutability contract

| Tables | Contract |
|---|---|
| bid_revisions, actuals | Append-only. The service layer exposes no update or delete. |
| auth_tokens | Insert, then consumed_at/revoked_at set once. Never edited otherwise. |
| email_events | Insert, then status transitions queued to sent/failed once. |
| messages | Insert-only audit records. |
| everything else | Mutable through application services only. |

## Visibility

| Audience | Sees |
|---|---|
| Owner/admin | Everything via /admin/database (secret-bearing columns never rendered) and the CLI. |
| End user | Only their own jobs, client-safe proposal fields, and their messages. Never economics, tokens, or other users' rows. |

## ER diagram

```mermaid
erDiagram
    users ||--o{ auth_tokens : "has one-time tokens"
    users ||--o{ messages : receives
    users ||--o{ jobs : "owns (customer)"
    users ||--o{ actuals : records
    jobs ||--|| job_settings : "works with"
    jobs ||--o{ measurements : "measured by"
    jobs ||--o{ work_items : "scoped by"
    jobs ||--o{ bid_revisions : "priced as"
    jobs ||--o{ actuals : accrues
    bid_revisions ||--o{ bid_revisions : "parent of"
    messages ||--o{ email_events : "delivered as"
    price_book ||..o{ bid_revisions : "prices (frozen into snapshots)"
    price_book ||--o{ price_book_history : "lineage of changes"
    jobs ||--o{ capture_sessions : "captured by"
    capture_sessions ||--o{ measurements : groups
    jobs ||--o{ schedule_blocks : planned
    schedule_blocks ||--o{ schedule_assignments : "crewed by"
    crew_members ||--o{ schedule_assignments : works
    users ||--o{ device_credentials : registers
    price_cache ||..o{ bid_revisions : "provider cache"
    app_settings ||..|| app_settings : "key-value"
```

## Migration process

1. Edit `webapp/models.py`.
2. `set BUILDERSIM_DATABASE=<temp> && .venv/Scripts/python -m alembic revision --autogenerate -m "..."`, then review the generated script by hand.
3. `flask --app webapp db-upgrade` (backs up a non-empty database first,
   then upgrades to head). The app factory does the same automatically at
   startup when the database is behind head.
4. Regenerate the table inventory below and update this file in the same
   commit.

## Backup process

- `flask --app webapp db-backup` writes a timestamped copy to
  `instance/Backups/`.
- Every automatic or CLI migration of a non-empty database writes a
  `-pre-migration` backup first, fail-closed.

## Table purposes

| Table | Purpose |
|---|---|
| users | Accounts: admins and end users, status, role, session epoch, lockout state. |
| auth_tokens | One-time invite/verify/reset token digests with purpose, expiry, consumed/revoked. |
| messages | Admin-originated application messages to users (audit record). |
| email_events | Every outbound email attempt with the provider's honest outcome. |
| jobs | Jobs with optional end-user (customer) ownership. |
| job_settings | Current working estimating settings per job (sealed revisions snapshot their own). |
| measurements | Measured dimensions with full MeasurementRef provenance and the verification gate. |
| work_items | Working scope rows: assembly id, stable engine uuid, inputs. |
| bid_revisions | Immutable priced snapshots: full engine Job + Rollup + GapReport, denormalized totals. |
| price_book | CURRENT material price book rows with supplier, quote date, confidence, active flag. |
| price_book_history | Append-only lineage of every price book change (prior values, who, when). |
| price_cache | Provider response cache (reserved; populated when live providers cache). |
| actuals | Append-only field actuals (labor hours, material qty, known material cost) for estimate-vs-actual. |
| capture_sessions | One row per measurement-provider interaction: provider, operator, device, idempotency ref, honest status. |
| app_settings | Application-level key-value settings. |
| device_credentials | Capture-client bearer credentials: digests only, ingestion scope, revocable. |
| crew_members | The people you schedule (trade, optional SOC code, active flag). |
| schedule_blocks | Planned work blocks; actual start/complete timestamps kept separate. |
| schedule_assignments | Crew membership of each schedule block. |
| alembic_version | Alembic migration bookkeeping. |

## Table inventory (generated from the migrated schema)

### actuals
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| job_id | INTEGER | no | FK jobs.id ON DELETE CASCADE |
| revision_id | INTEGER | yes | FK bid_revisions.id ON DELETE SET NULL |
| work_item_uuid | VARCHAR(36) | yes |  |
| soc_code | VARCHAR(16) | yes |  |
| kind | VARCHAR(16) | no |  |
| value | VARCHAR(32) | no |  |
| unit | VARCHAR(16) | no |  |
| recorded_on | DATE | no |  |
| note | TEXT | yes |  |
| created_by_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| created_at | DATETIME | no |  |
| sku | VARCHAR(64) | yes |  |

CHECK: `kind IN ('labor_hours', 'material_qty', 'material_cost')`; `CAST(value AS REAL) > 0.0`

INDEX: ix_actuals_job ['job_id']

### alembic_version
| Column | Type | Null | Notes |
|---|---|---|---|
| version_num | VARCHAR(32) | no | PK |

### app_settings
| Column | Type | Null | Notes |
|---|---|---|---|
| key | VARCHAR(64) | no | PK |
| value_json | TEXT | no |  |

### auth_tokens
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| user_id | INTEGER | no | FK users.id ON DELETE CASCADE |
| purpose | VARCHAR(16) | no |  |
| token_hash | VARCHAR(64) | no | UNIQUE |
| issued_at | DATETIME | no |  |
| expires_at | DATETIME | no |  |
| consumed_at | DATETIME | yes |  |
| revoked_at | DATETIME | yes |  |

CHECK: `purpose IN ('invite', 'verify', 'reset')`

INDEX: ix_auth_tokens_user_purpose ['user_id', 'purpose']

### bid_revisions
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| job_id | INTEGER | no | UNIQUE, FK jobs.id ON DELETE CASCADE |
| revision_number | INTEGER | no | UNIQUE |
| parent_revision_id | INTEGER | yes | FK bid_revisions.id ON DELETE SET NULL |
| reason | VARCHAR(16) | no |  |
| label | VARCHAR(64) | no |  |
| book_label | VARCHAR(64) | no |  |
| priced_on | DATE | no |  |
| engine_schema_version | INTEGER | no |  |
| snapshot_json | TEXT | no |  |
| direct_cost | VARCHAR(32) | yes |  |
| price | VARCHAR(32) | yes |  |
| total | VARCHAR(32) | yes |  |
| cost_only | BOOLEAN | no |  |
| quality_score | VARCHAR(16) | no |  |
| created_at | DATETIME | no |  |

CHECK: `revision_number >= 1`; `reason IN ('sealed', 'repriced', 'edited')`

### capture_sessions
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(32) | no | UNIQUE |
| job_id | INTEGER | no | FK jobs.id ON DELETE CASCADE |
| provider_id | VARCHAR(48) | no |  |
| provider_type | VARCHAR(24) | no |  |
| operator_user_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| device_info | VARCHAR(255) | yes |  |
| client_ref | VARCHAR(128) | yes | UNIQUE |
| status | VARCHAR(16) | no |  |
| error | TEXT | yes |  |
| accepted_count | INTEGER | no |  |
| started_at | DATETIME | no |  |
| completed_at | DATETIME | yes |  |

CHECK: `provider_type IN ('manual', 'laser', 'lidar_roomplan', 'arcore_depth', 'rgb_metric_depth', 'imported_plan', 'external_device', 'simulated')`; `status IN ('completed', 'failed')`

INDEX: ix_capture_sessions_job ['job_id']; ix_capture_sessions_provider ['provider_id']

### crew_members
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(32) | no | UNIQUE |
| name | VARCHAR(128) | no |  |
| trade | VARCHAR(64) | no |  |
| soc_code | VARCHAR(16) | yes |  |
| notes | TEXT | yes |  |
| active | BOOLEAN | no |  |
| created_at | DATETIME | no |  |

### device_credentials
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(32) | no | UNIQUE |
| label | VARCHAR(128) | no |  |
| secret_hash | VARCHAR(64) | no | UNIQUE |
| scope | VARCHAR(32) | no |  |
| created_by_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| created_at | DATETIME | no |  |
| expires_at | DATETIME | yes |  |
| revoked_at | DATETIME | yes |  |
| last_used_at | DATETIME | yes |  |
| use_count | INTEGER | no |  |

CHECK: `scope IN ('measurements:ingest')`

### email_events
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| message_id | INTEGER | yes | FK messages.id ON DELETE SET NULL |
| to_email | VARCHAR(255) | no |  |
| subject | VARCHAR(255) | no |  |
| template | VARCHAR(64) | no |  |
| body | TEXT | no |  |
| status | VARCHAR(16) | no |  |
| provider | VARCHAR(32) | no |  |
| provider_error | TEXT | yes |  |
| created_at | DATETIME | no |  |
| sent_at | DATETIME | yes |  |

CHECK: `status IN ('queued', 'sent', 'failed')`

INDEX: ix_email_events_created ['created_at']

### job_settings
| Column | Type | Null | Notes |
|---|---|---|---|
| job_id | INTEGER | no | PK, FK jobs.id ON DELETE CASCADE |
| overhead_method | VARCHAR(16) | no |  |
| annual_overhead | VARCHAR(32) | yes |  |
| annual_billable_hours | VARCHAR(32) | yes |  |
| overhead_pct | VARCHAR(32) | yes |  |
| contingency_pct | VARCHAR(32) | no |  |
| target_margin_pct | VARCHAR(32) | no |  |
| material_tax_rate | VARCHAR(32) | no |  |
| labor_taxable | BOOLEAN | no |  |
| burden_json | TEXT | no |  |
| staleness_windows_json | TEXT | no |  |

CHECK: `CAST(contingency_pct AS REAL) >= 0.0`; `CAST(target_margin_pct AS REAL) >= 0.0 AND CAST(target_margin_pct AS REAL) < 0.95`; `overhead_method IN ('per_labor_hour', 'pct_of_direct')`

### jobs
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(48) | no | UNIQUE |
| name | VARCHAR(255) | no |  |
| client_name | VARCHAR(255) | yes |  |
| site_zip | VARCHAR(10) | no |  |
| status | VARCHAR(16) | no |  |
| owner_user_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |

CHECK: `status IN ('draft', 'bid', 'won', 'lost', 'complete')`

INDEX: ix_jobs_owner ['owner_user_id']

### measurements
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| job_id | INTEGER | no | UNIQUE, FK jobs.id ON DELETE CASCADE |
| key | VARCHAR(64) | no | UNIQUE |
| label | VARCHAR(255) | no |  |
| value | VARCHAR(32) | no |  |
| unit | VARCHAR(16) | no |  |
| source | VARCHAR(255) | no |  |
| method | VARCHAR(24) | no |  |
| captured_at | DATETIME | no |  |
| confidence | VARCHAR(8) | no |  |
| verification_status | VARCHAR(16) | no |  |
| device_meta | TEXT | yes |  |
| created_at | DATETIME | no |  |
| updated_at | DATETIME | no |  |
| capture_session_id | INTEGER | yes | FK capture_sessions.id ON DELETE SET NULL |

CHECK: `confidence IN ('high', 'medium', 'low')`; `method IN ('manual', 'laser', 'lidar_roomplan', 'arcore_depth', 'rgb_metric_depth', 'imported_plan')`; `CAST(value AS REAL) > 0.0`; `verification_status IN ('unverified', 'confirmed', 'corrected')`

### messages
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(32) | no | UNIQUE |
| user_id | INTEGER | no | FK users.id ON DELETE CASCADE |
| job_id | INTEGER | yes | FK jobs.id ON DELETE SET NULL |
| kind | VARCHAR(24) | no |  |
| subject | VARCHAR(255) | no |  |
| body | TEXT | no |  |
| created_by_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| created_at | DATETIME | no |  |

CHECK: `kind IN ('invitation', 'password_reset', 'proposal_available', 'job_update', 'custom')`

INDEX: ix_messages_user ['user_id']

### material_price_observations
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(32) | no | UNIQUE |
| sku | VARCHAR(64) | yes | matching price_book sku when known |
| item | VARCHAR(255) | no |  |
| provider | VARCHAR(32) | no | supplier_csv / manual / future live ids |
| provider_ref | VARCHAR(128) | yes |  |
| unit_price | VARCHAR(32) | no | Decimal-as-TEXT |
| uom | VARCHAR(16) | no |  |
| location_zip | VARCHAR(10) | yes | named gap when NULL |
| availability | VARCHAR(32) | yes | named gap when NULL |
| delivery_cost | VARCHAR(32) | yes | named gap when NULL, never zero |
| fees | VARCHAR(32) | yes | named gap when NULL, never zero |
| source_url | VARCHAR(500) | yes | http(s) only |
| brand | VARCHAR(128) | yes | identity metadata (named gap when NULL) |
| model_number | VARCHAR(128) | yes | identity metadata |
| upc | VARCHAR(32) | yes | identity metadata |
| pack_quantity | VARCHAR(16) | yes | identity metadata |
| attributes_json | TEXT | yes | structured facts (grade/species/length) |
| raw_evidence_json | TEXT | yes | sanitized allowlisted provider snapshot, bounded |
| evidence_sha256 | VARCHAR(64) | yes | fingerprint of the snapshot |
| observed_at | DATETIME | no |  |
| valid_until | DATE | yes |  |
| confidence | VARCHAR(16) | no |  |
| note | TEXT | yes |  |
| accepted_at | DATETIME | yes | set by explicit admin Accept only |
| accepted_by_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| created_by_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| created_at | DATETIME | no |  |

CHECK: `confidence IN ('confirmed', 'seed')`. An observation is a
CANDIDATE price, never automatically the estimating price; only an
explicit admin Accept writes price_book (with history).

### provider_events
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| provider | VARCHAR(32) | no | indexed |
| kind | VARCHAR(16) | no | CHECK success/failure |
| category | VARCHAR(32) | no | e.g. not_configured / fixture_playback / malformed |
| detail | VARCHAR(500) | yes | sanitized, bounded; never secrets |
| created_at | DATETIME | no |  |

Append-only provider diagnostics for the validation harness health
panel.

### price_book
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| sku | VARCHAR(64) | no | UNIQUE |
| item | VARCHAR(255) | no |  |
| unit | VARCHAR(16) | no |  |
| cost | VARCHAR(32) | yes |  |
| supplier | VARCHAR(128) | yes |  |
| quoted_on | DATE | yes |  |
| confidence | VARCHAR(16) | no |  |
| active | BOOLEAN | no |  |
| updated_at | DATETIME | no |  |

CHECK: `confidence IN ('confirmed', 'escalated', 'seed', 'unresolved')`

### price_book_history
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| entry_id | INTEGER | no | FK price_book.id ON DELETE CASCADE |
| sku | VARCHAR(64) | no |  |
| item | VARCHAR(255) | no |  |
| unit | VARCHAR(16) | no |  |
| cost | VARCHAR(32) | yes |  |
| supplier | VARCHAR(128) | yes |  |
| quoted_on | DATE | yes |  |
| confidence | VARCHAR(16) | no |  |
| active | BOOLEAN | no |  |
| change | VARCHAR(16) | no |  |
| note | TEXT | yes |  |
| changed_by_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| changed_at | DATETIME | no |  |

CHECK: `change IN ('updated', 'deactivated', 'reactivated')`; `confidence IN ('confirmed', 'escalated', 'seed', 'unresolved')`

INDEX: ix_price_book_history_sku ['sku']

### price_cache
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| provider | VARCHAR(32) | no | UNIQUE |
| kind | VARCHAR(16) | no | UNIQUE |
| key | VARCHAR(64) | no | UNIQUE |
| metro | VARCHAR(16) | yes | UNIQUE |
| payload_json | TEXT | no |  |
| as_of | DATE | yes |  |
| fetched_at | DATETIME | no |  |

CHECK: `kind IN ('material', 'labor')`

### schedule_assignments
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| block_id | INTEGER | no | UNIQUE, FK schedule_blocks.id ON DELETE CASCADE |
| crew_member_id | INTEGER | no | UNIQUE, FK crew_members.id ON DELETE CASCADE |

### schedule_blocks
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(32) | no | UNIQUE |
| job_id | INTEGER | no | FK jobs.id ON DELETE CASCADE |
| work_item_uuid | VARCHAR(36) | yes |  |
| work_date | DATE | no |  |
| start_time | VARCHAR(5) | yes |  |
| end_time | VARCHAR(5) | yes |  |
| status | VARCHAR(16) | no |  |
| notes | TEXT | yes |  |
| actual_started_at | DATETIME | yes |  |
| actual_completed_at | DATETIME | yes |  |
| created_at | DATETIME | no |  |

CHECK: `status IN ('planned', 'started', 'completed', 'cancelled')`; `(start_time IS NULL AND end_time IS NULL) OR (start_time IS NOT NULL AND end_time IS NOT NULL AND start_time < end_time)`

INDEX: ix_schedule_blocks_date ['work_date']; ix_schedule_blocks_job ['job_id']

### users
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| public_id | VARCHAR(32) | no | UNIQUE |
| email | VARCHAR(255) | no | UNIQUE |
| password_hash | VARCHAR(255) | yes |  |
| role | VARCHAR(16) | no |  |
| status | VARCHAR(16) | no |  |
| session_epoch | INTEGER | no |  |
| failed_logins | INTEGER | no |  |
| locked_until | DATETIME | yes |  |
| invited_by_id | INTEGER | yes | FK users.id ON DELETE SET NULL |
| created_at | DATETIME | no |  |
| verified_at | DATETIME | yes |  |
| disabled_at | DATETIME | yes |  |

CHECK: `email = lower(email)`; `role IN ('admin', 'end_user')`; `status IN ('invited', 'active', 'disabled')`

### work_items
| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| job_id | INTEGER | no | FK jobs.id ON DELETE CASCADE |
| item_uuid | VARCHAR(36) | no | UNIQUE |
| position | INTEGER | no |  |
| assembly_id | VARCHAR(64) | no |  |
| name | VARCHAR(255) | no |  |
| inputs_json | TEXT | no |  |
| waste_pct_override | VARCHAR(32) | yes |  |

INDEX: ix_work_items_job ['job_id']

