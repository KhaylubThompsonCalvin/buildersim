# BuilderSim Persistence + Auth Foundation - Implementation Plan (Plan 2 execution)

**Goal:** replace the in-memory DemoStore with durable SQLAlchemy/SQLite
persistence behind the existing frontend contracts, and add the authorized
application foundation around it: admin and end-user authentication with
email verification, invitations, password reset, admin-to-user
communication, database administration surfaces, immutable bid revisions
with explicit Reprice, per-source staleness, and the actuals boundary.

**Specs of record:** `2026-08-30-persistence-web-surface-design.md` (Plan 2)
and `2026-08-30-frontend-experience-design.md`. Where this plan deviates
(noted below), the deviation is deliberate and the spec is updated in the
same commit that implements it.

**New dependencies:** `sqlalchemy 2.0.43` (ORM/core), `alembic 1.16.2`
(schema versioning; `create_all` is not the production mechanism),
`argon2-cffi 25.1.0` (Argon2id password hashing; modern memory-hard KDF,
prebuilt wheels, no custom crypto). Session signing and CSRF reuse Flask's
existing itsdangerous/secrets machinery; no flask-login/flask-wtf, keeping
the auth surface small and auditable.

## Invariant gates (checked at every phase)

1. Never invent a number: exclusion and gap behavior survive the database;
   round-trip tests prove totals identical before and after persistence.
2. Engine purity: `tests/test_architecture.py` stays green; nothing under
   `engine/` imports SQLAlchemy, Flask, or webapp.
3. Immutable history: sealed revisions have no update/delete path in the
   service layer; reproducibility is snapshot-based.
4. Explicit Reprice: POST-only, holds physical quantities fixed, re-resolves
   prices, new revision with delta; reads never reprice.
5. Proposal privacy: allowlist serializer boundary extended to the end-user
   portal; tested on serializer output, rendered HTML, and end-user HTTP.
6. Measurement provenance: MeasurementRef fields persist; the unverified
   gate persists; confirmed values survive restart and rescan.
7. Security: Argon2id hashes only; tokens stored as SHA-256 digests,
   single-use, purpose-bound, time-limited; CSRF on all state changes;
   session epoch invalidation; object-level authorization everywhere.
8. Database safety: FK enforcement ON, constraints at the DB boundary,
   timestamped backup before migrating a non-empty database.

## Task order (dependencies first, fixture churn minimized)

1. **Engine: per-source staleness.** Replace `staleness_days` with
   `staleness_windows` (longest-prefix match on PriceRef.source, default 90,
   `bls:oews` 730, `bls:ppi` 90) in JobSettings, PriceContext, quality.py,
   assemble.py, CLI, example job, and all test fixtures. Deviation from the
   frozen frontend behavior is none: the demo seed adopts the new field.
2. **Engine: caller-supplied identity.** `build_job` accepts optional
   `job_id` and per-item `id` so persisted work items keep stable identity.
3. **DB core.** `webapp/db.py` (engine/session, FK pragma, Base),
   `webapp/models.py` (full schema below), Alembic wiring
   (`webapp/migrations/`, batch mode for SQLite), initial revision,
   fresh-db upgrade test, FK-enforcement test, `alembic check` drift test.
4. **Security core.** `webapp/security.py`: Argon2id hash/verify, token
   issue/consume (digest storage), CSRF issue/verify, login/admin/portal
   decorators, session epoch checks, login throttling.
5. **Services.** `webapp/services/`: users (invite, verify, set password,
   authenticate, reset, disable/reactivate), emailer (provider protocol,
   outbox + SMTP, honest delivery states), jobs (DbStore facade preserving
   the DemoStore interface: JobView/RevisionView, price draft, seal,
   reprice, measurements), seed (demo fixtures priced through the engine).
6. **DemoStore replacement.** Routes and templates keep their contracts;
   `demo.py` retires; tests updated to an authenticated, DB-backed fixture
   app; restart-persistence test added.
7. **Auth blueprints + templates.** Login/logout, verify/set-password,
   forgot/reset; CSRF wired into base template and HTMX headers.
8. **Admin area.** `/admin`: dashboard, users + invitations, communications
   (compose to user/job), development outbox (dev-only), database
   inspection (health, alembic revision, tables, row counts, columns,
   read-only browse), backups.
9. **End-user portal.** `/portal`: my jobs, client-safe proposal, messages;
   object-level authorization tests (cannot reach another user's job by any
   route).
10. **Estimating persistence.** Immutable revision snapshots (criterion 6
    reproducibility test mutates book AND packs), explicit Reprice
    (criterion 7; frontend control goes live), proposal privacy re-proved
    against persistence and portal (criterion 8), actuals boundary.
11. **CLI + runbook.** `flask admin create|reset-password`, `flask
    db-status|db-schema|db-backup`; `docs/database/schema.md` (full schema +
    Mermaid ER) and `docs/database/runbook.md`.
12. **Acceptance.** Full pytest suite; Playwright acceptance across five
    viewports covering admin flow, end-user flow, security denials,
    estimating flow with Reprice, database admin flow, and restart
    persistence; browser quality checks; security review.

## Schema (implemented in task 3, documented fully in docs/database/)

users, auth_tokens, messages, email_events, jobs, job_settings,
measurements, work_items, bid_revisions, price_book, price_cache, actuals,
app_settings (+ alembic_version). Constraints: CHECK-bound enums, UNIQUE
normalized emails and token digests, UNIQUE (job, revision_number), FK
integrity with deliberate ON DELETE, indexes on lookup paths, random public
identifiers on externally visible rows. Details and the ER diagram live in
`docs/database/schema.md` once implemented.

## Deviations from the Plan 2 spec (deliberate, recorded here)

- The spec's numbered-script migration runner is replaced by Alembic: the
  authorized foundation now includes auth/email tables that will evolve,
  and the owner explicitly requires Alembic-based versioning. The spec's
  fail-closed backup-before-migration rule is kept.
- Drafts keep the current frontend behavior (every job carries at least one
  priced revision; edits add revisions with reason `edited`) rather than
  the spec's draft-until-seal model, because the shipped frontend contract
  already works that way. Immutability, reproducibility, and explicit
  Reprice are unchanged in substance.

## Out of scope (unchanged)

RoomPlan/ARCore/RGB-depth inference, IoT hardware, analytics/Tableau,
scheduling, 1build, HUD crosswalk expansion, public self-signup.
