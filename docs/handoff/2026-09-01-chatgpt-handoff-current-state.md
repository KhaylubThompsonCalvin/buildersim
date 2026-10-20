# Manors.ai / BuilderSim: Complete Current-State Handoff

> SUPERSEDED for current status by
> [2026-09-01-chatgpt-handoff-v1-runway.md](2026-09-01-chatgpt-handoff-v1-runway.md)
> (the v1 completion runway on branch feat/v1-completion-runway). This
> document remains the plain-language guide to the database and product
> foundations.

**Date:** 2026-09-01, written immediately after the Autonomous Product
Runway merge.
**For:** ChatGPT, another developer, or the owner, with zero prior context.
**Repo:** `C:\Users\Admin\Projects\buildersim`
**GitHub:** https://github.com/KhaylubThompsonCalvin/buildersim
**Master:** `9c69f60a7bc3e07340c638390297cfff856d1f83` (local, origin, and
live GitHub all match; clean working tree)
**Owner:** Khaylub Thompson-Calvin

Every number in this document was verified on the date above, not copied
from older records.

---

## 1. Program purpose

**Manors.ai** is the owner's venture: technology for home services and
skilled trades that disappears into the background (scheduling, estimates,
communication between homeowners and tradespeople).

**BuilderSim** is its first product: construction estimating software for a
solo contractor or small trade company. It turns field measurements into a
defensible bid (materials, burdened labor, overhead, contingency, margin,
price) and now also handles the surrounding business: customer accounts,
proposals, communications, price management, and job actuals.

**The business problem:** small contractors lose money on bids built from
guessed numbers and win or lose work without knowing why. A bid whose
numbers cannot be traced is worse than no bid, because it looks finished.

**The central philosophy: NEVER INVENT A NUMBER.**

- A value that cannot be sourced is not estimated, averaged, defaulted, or
  zero-filled. It is excluded from the arithmetic and named as a gap.
- Every monetary value carries a PriceRef: source, date, confidence, and
  the rule that computed it. Every measurement carries the same kind of
  provenance.
- A bid is a promise: sealed revisions are immutable snapshots, so a
  reopened bid shows exactly what was promised even after prices, packs,
  or settings change. Repricing is always an explicit action that creates
  a new revision with a visible delta; nothing reprices on read.
- Measurements from any device or import are EVIDENCE, not truth: they
  stay unverified until the contractor confirms or corrects them, and
  unverified values never reach the engine.
- Clients see scope and price, never internal economics; that boundary is
  a serializer, not a stylesheet.

## 2. Current phase map

| Phase | Status |
|---|---|
| Estimator engine (takeoff, pricing, burden, rollup, gaps, quality, CLI) | COMPLETE |
| Frontend experience (all contractor screens, mobile-first) | COMPLETE |
| Persistence (SQLAlchemy 2.x + SQLite + Alembic) | COMPLETE |
| Authentication (admin + end user, Argon2id, sessions, CSRF, lockout) | COMPLETE |
| End-user portal (own jobs, client-safe proposal, messages) | COMPLETE |
| Email verification / invitations / password reset | COMPLETE |
| Admin communications (messages with honest delivery status) | COMPLETE |
| Price Book (operational CRUD with history lineage) | COMPLETE |
| Settings (persistent, validated, per-source staleness) | COMPLETE |
| Revisions / explicit Reprice / reproducibility | COMPLETE |
| Measurement provider foundation (registry, sessions, ingestion API) | COMPLETE (software side) |
| Actuals (append-only workflow + estimate-vs-actual service) | COMPLETE (foundation) |
| Internal analytics + export boundary + data dictionary | COMPLETE (foundation) |
| Database administration (read-only admin surface + owner CLI + runbook) | COMPLETE |
| Real hardware capture (RoomPlan, ARCore, laser, RGB depth) | NOT STARTED: OWNER DEVICE REQUIRED |
| Production deployment / real email provider / hardening for the internet | NOT STARTED |
| Scheduling / crew workflow | LATER |
| Tableau / external BI | LATER |
| 1build live material pricing | LATER |
| HUD ZIP-CBSA completion | LATER |
| Public signup / marketplace | LATER (deliberately excluded for now) |

## 3. Confirmed working system

**WORKING PRODUCTION-LIKE SOFTWARE** (proven by pytest and Playwright):

- The whole estimating chain: job creation, measurement confirmation,
  engine-priced estimates, lineage, immutable revisions, explicit Reprice
  with deltas, client-safe proposals.
- Accounts end to end: admin bootstrap via CLI, login/logout/lockout,
  admin-invited end users, single-use verification links, password reset
  that kills old sessions, disable/reactivate.
- Operational price book with append-only history; persistent settings
  (business identity, estimating defaults, burden, staleness windows).
- Measurement providers: manual entry (lands confirmed; the human is the
  source), validated JSON import (lands unverified), the secure ingestion
  API with capture sessions and idempotency.
- Actuals recording, estimate-vs-actual comparison with named gaps,
  internal analytics with honest UNAVAILABLE states, allowlisted CSV
  exports.
- Admin database inspection, backups, migrations with automatic
  pre-migration backups.

**SIMULATED / DEVELOPMENT ONLY** (real software, honestly labeled):

- The simulated room scan provider and the external-bridge fixture
  provider (exercise the exact production contract; unavailable when the
  app runs in production mode).
- The development email outbox (no mail ever leaves the machine; the page
  does not exist in production).
- The demo seed dataset (development only; never seeds production).

**NOT IMPLEMENTED:**

- Any real device capture: Apple RoomPlan/LiDAR, Android ARCore,
  Bluetooth laser meters, RGB metric-depth inference, native mobile apps.
- Production deployment, real SMTP account, device API tokens.
- Scheduling, payroll, payments, 1build, Tableau, public signup.

## 4. Database (plain language)

- **Technology:** SQLite (a single file) accessed through SQLAlchemy 2.x.
- **Path:** `instance/buildersim.sqlite` (override with the
  `BUILDERSIM_DATABASE` environment variable).
- **Migrations:** Alembic, scripts in `webapp/migrations/`. Current head:
  `307a14b6232d` (three revisions). The app backs up a non-empty database
  automatically before migrating it; backups land in `instance/Backups/`.

Plain-language glossary:

- **Database:** one file holding all the application's saved information.
- **Table:** one kind of record (users, jobs, measurements), like a
  spreadsheet tab.
- **Row:** one record. **Column:** one field every record of that kind has.
- **Primary key (PK):** the column that uniquely identifies a row.
- **Foreign key (FK):** a column pointing at a row in another table; the
  database refuses references to rows that do not exist.
- **Index:** a lookup structure that makes certain queries fast.
- **Constraint:** a rule the database itself enforces (allowed values,
  uniqueness, positivity), so bad data cannot even be saved.
- **Schema:** the full shape of all tables, columns, and rules.
- **Migration:** a scripted, ordered change to the schema.
- **Alembic:** the tool that tracks which migrations a database has and
  applies the missing ones.

The 16 tables (view any of them read-only at `/admin/database`):

| Table | Purpose | Relationships | Edit via app? | Direct edits? |
|---|---|---|---|---|
| users | Accounts, roles, status, lockout | invited_by self-FK | yes (admin user mgmt) | never (hashes, epochs) |
| auth_tokens | One-time invite/reset token DIGESTS | user | app-managed only | never |
| messages | Admin-to-user message audit | user, job | yes (send) | avoid (audit trail) |
| email_events | Every outbound email attempt + honest status | message | app-managed | avoid (audit trail) |
| jobs | Jobs, customer ownership | owner user | yes | avoid |
| job_settings | Per-job estimating settings | job | app-managed | avoid |
| measurements | Measured dimensions + full provenance | job, capture session | yes (confirm/correct) | never (provenance) |
| work_items | Scope rows (assembly + inputs) | job | yes (measure/apply) | avoid |
| bid_revisions | IMMUTABLE priced snapshots | job, parent revision | append-only via app | NEVER |
| price_book | Current price per SKU | history | yes (price book UI) | avoid |
| price_book_history | Append-only price change lineage | entry, user | app-managed | NEVER |
| price_cache | Provider response cache (reserved) | none | app-managed | fine to clear |
| capture_sessions | Provider interactions + idempotency | job, operator | app-managed | avoid |
| actuals | Append-only field actuals | job, revision, user | yes (actuals UI) | NEVER |
| app_settings | Settings groups as JSON | none | yes (settings UI) | avoid |
| alembic_version | Migration bookkeeping | none | never | NEVER |

Full column-level reference with the ER diagram:
`docs/database/schema.md`. Field classifications for export:
`docs/database/data-dictionary.md`.

## 5. Owner database commands

All from the repo root (source of truth: `docs/database/runbook.md`).

```
.venv\Scripts\python -m flask --app webapp db-status     (status + row counts + Alembic revision)
.venv\Scripts\python -m flask --app webapp db-schema     (every table, column, constraint)
.venv\Scripts\python -m flask --app webapp db-backup     (timestamped backup)
.venv\Scripts\python -m flask --app webapp db-upgrade    (backup, then migrate to head)
sqlite3 instance\buildersim.sqlite                       (open directly)
```

Inside sqlite3:

```
.tables                                   (list tables)
.schema users                             (one table's schema)
SELECT id, email, role, status, verified_at FROM users;
SELECT * FROM jobs;
SELECT key, label, value, unit, method, confidence, verification_status
  FROM measurements WHERE job_id = 1;
SELECT job_id, revision_number, reason, price, total, priced_on
  FROM bid_revisions ORDER BY job_id, revision_number;
SELECT sku, item, cost, supplier, quoted_on, confidence, active
  FROM price_book ORDER BY sku;
SELECT sku, change, cost, changed_at, note FROM price_book_history
  ORDER BY changed_at DESC;
SELECT kind, soc_code, sku, value, unit, recorded_on FROM actuals
  ORDER BY id DESC;
SELECT provider_id, provider_type, status, accepted_count, started_at
  FROM capture_sessions ORDER BY id DESC;
SELECT * FROM alembic_version;            (current Alembic revision)
```

## 6. Admin capabilities

Every row below: WORKING, pytest-TESTED, Playwright-VERIFIED, ADMIN ONLY,
and PERSISTENT unless noted.

| Capability | Notes |
|---|---|
| Admin login / logout | lockout after 5 failures; sessions invalidated on reset/disable |
| Admin creation | CLI `flask admin-create` (hidden prompts; Argon2id only; run in a real terminal) |
| Password reset | CLI `flask admin-reset-password` or the email reset flow |
| Users and invitations | invite, resend (revokes prior link), revoke, disable, reactivate, assign jobs |
| Email verification | single-use, purpose-bound, expiring, digest-stored links |
| Communications | compose to user/job; honest sent/failed provider status; audit log |
| Development outbox | DEV ONLY: inspect generated links; absent in production |
| Jobs / estimating | full flow incl. measure, estimate, lineage, revisions, Reprice, proposal, steps |
| Price Book | create/update/deactivate with history; eligibility and staleness per row |
| Settings | business identity, estimating defaults, burden, staleness windows |
| Measurement providers | registry view with capabilities, sessions, last errors |
| Measurement ingestion API | POST /api/jobs/<slug>/measurements (session + CSRF; idempotent) |
| Actuals | record labor hours / material qty / known cost; estimate-vs-actual view |
| Analytics | defined metrics; honest UNAVAILABLE; CSV exports |
| Database administration | health, revision vs head, tables, row counts, read-only browsing, backups list |

## 7. End-user capabilities

An end user (customer) can, after accepting an emailed invitation and
setting a password:

- log in and land in the portal
- see ONLY their own jobs (object-level: another user's job returns 404
  by direct URL, fetch, or form; existence never leaks)
- see their client-safe proposal (scope, dimensions, single price, tax,
  total, terms) and messages sent to them
- reset their own password

Explicitly forbidden (enforced by role checks and tested by direct HTTP):
every /admin surface, the internal estimate/lineage/revisions/measure
pages, price book (read and write), settings (read and write), actuals,
analytics and exports, the ingestion API, and all internal economics
(cost, wages, burden, overhead, break-even, margin) anywhere.

## 8. The estimator (owner-friendly)

- **Takeoff:** assembly packs (YAML files) turn your measurements into
  material quantities and labor hours, with waste and trade-correct
  rounding. 13 assemblies ship across framing, drywall/paint, concrete,
  and a generic escape hatch.
- **Materials:** each line prices from the price book; a line without a
  sourced price shows a dashed "no sourced value" and is excluded.
- **Labor:** wages resolve per trade (SOC code); the demo replays a
  recorded real BLS wage; live BLS lookup exists in the CLI.
- **Burden:** employer costs (FICA, unemployment, workers comp per trade,
  liability, benefits) as fractions of wage.
- **Overhead:** recovered per labor hour by default (a pallet of fixtures
  consumes no truck time); percent-of-direct available.
- **Contingency:** risk cover, inside break-even, below the margin line.
- **Margin/price:** price = break-even divided by (1 - margin), never
  markup multiplication; the UI always shows both figures side by side.
  Blank overhead means COST ONLY, never an industry average.
- **Gaps and quality:** every excluded value is named; the quality score
  is computed from real gaps, never asserted.
- **PriceRef and lineage:** every number's source, date, confidence, and
  rule, on the lineage page.
- **Revisions:** immutable snapshots; reopening reproduces the original
  totals after any price/pack/settings change.
- **Reprice:** explicit button; holds quantities fixed, re-resolves
  prices, appends a revision, shows the delta.
- **Proposal privacy:** the client document is built by an allowlist
  serializer; tests scan the serializer, the HTML, and end-user HTTP.

## 9. Measurements

- **MeasurementRef:** value, unit, source, method, captured_at,
  confidence, verification_status: the PriceRef idea for physical
  dimensions.
- **Capture sessions:** every provider interaction is recorded (provider,
  operator, device, honest completed/failed status, idempotency key).
- **Provider registry:** declares each provider's type, version,
  simulated flag, availability, supported units/methods, device needs,
  and whether confirmation is required (only manual entry skips it,
  because the human IS the source).
- **Providers today:** manual (confirmed), JSON import (unverified),
  simulated room scan (SIMULATED, dev-only), external-bridge fixture
  (SIMULATED, dev-only; exercises the exact API contract a native client
  will use).

The trust gate, always:

```
provider result -> UNVERIFIED -> contractor confirms/corrects
               -> verified -> estimate input
```

**NOT implemented:** real RoomPlan/LiDAR, ARCore, Bluetooth laser, RGB
metric depth. All require the owner's devices and toolchains; the
research spec and decision live in
`docs/superpowers/specs/2026-09-01-measurement-hardware-research.md`.

## 10. Actuals and analytics

- **Actuals:** admin records actual labor hours (by SOC), material
  quantities (by SKU), and known material costs, append-only, with notes
  and dates. Recording actuals never changes any estimate.
- **Estimate-vs-actual:** computed ONLY where both sides exist. A missing
  actual is a named gap ("labor SOC 47-2051: no actual hours recorded"),
  never a zero; an unmatched actual is named too.
- **Analytics (/admin/analytics):** nine defined metrics (jobs by status,
  quality coverage, reprice deltas, verification rate, provider usage,
  actual availability, labor and material variance, price book
  coverage). A metric without enough data says UNAVAILABLE, because
  rendering zero would invent a number.
- **Tableau compatibility:** the export boundary serves allowlisted
  read-only CSVs per dataset; `docs/database/data-dictionary.md`
  classifies every exported field. A future BI layer plugs into this
  without schema surgery.

## 11. Security

- **Passwords:** Argon2id hashes only, everywhere, proven by a test that
  reads the raw SQLite file.
- **Tokens:** invite/reset links are 256-bit secrets stored only as
  SHA-256 digests; single-use, purpose-bound, expiring, revoked by
  reissue.
- **Sessions:** signed cookies (HttpOnly, SameSite=Lax, Secure in
  production, 12h), rotated at login, invalidated by epoch bump on
  reset/disable.
- **CSRF:** required on every mutating request (form field or HTMX
  header); tested.
- **Authorization:** role decorators on every surface plus object-level
  ownership on portal jobs (404 semantics).
- **Ingestion security:** admin session + CSRF, strict key allowlists
  (mass-assignment tested), bounded batches and strings, idempotency,
  simulated providers rejected in production at both entry points.
- **Admin boundaries:** database surface is read-only by construction; no
  SQL console; secret-bearing columns never rendered; exports
  allowlisted.
- **Dev-only features:** outbox and simulated providers vanish in
  production; production boot fails safe without trusted hosts or with
  the outbox email provider.
- **Known limitations (honest):** unknown-email login throttling is
  in-process memory (per-account lockout IS durable); the ingestion API
  rides the admin browser session (a scoped device-token scheme is a
  deliberate future design); Flask's dev server is not a production
  server (deployment phase not started).

## 12. Test evidence (verified 2026-09-01)

- pytest: **266 passed, 2 deselected** (the 2 are live-network BLS tests,
  excluded by design)
- Assembly validation: **13 assemblies OK**
- Migrations: fresh base-to-head, full down/up cycle, AND stepwise
  populated upgrade from the first revision (regression for a real
  defect found and fixed during the runway); zero model/migration drift
- Playwright (cumulative across the merged milestones): full-application
  acceptance and regression passes at 360x800, 390x844, 768x1024,
  1280x800, 1440x900; latest merged-master pass 31/31; restart
  persistence proven for jobs, measurements, revisions, prices, history,
  settings, actuals, sessions, messages, and accounts; zero unexpected
  console errors, zero 5xx, zero failed assets, zero page overflow
- Security: adversarial ingestion tests, enumeration/redirect/CSRF/
  lockout/epoch tests, proposal-privacy tests at three layers

## 13. Current repository state

- Branch: `master`, clean working tree
- master = origin/master = live GitHub `refs/heads/master` =
  `9c69f60a7bc3e07340c638390297cfff856d1f83`
- GitHub: https://github.com/KhaylubThompsonCalvin/buildersim
- Migration head: `307a14b6232d`
- Merged feature branches (safe to delete, deletion awaiting owner):
  `feat/autonomous-product-runway`, `feat/persistence-auth-foundation`
  (both also on origin), `feat/frontend-experience` (local only)

## 14. Remaining phases to Manors.ai v1

REQUIRED FOR V1:

1. **Owner Database + Admin Training**: the owner personally operates
   everything in sections 5 and 6 using the checklist in section 16.
2. **Real Measurement Hardware**: native capture client(s) against the
   existing ingestion contract, starting with the device-token design;
   needs the owner's Apple (and later Android) hardware and toolchains.
3. **Production Deployment + Security Hardening**: real host, HTTPS,
   production WSGI server, SMTP provider, environment secrets, monitoring,
   and a deployment runbook.
4. **Scheduling / Crew Workflow**: sub-project 2 (jobs to calendars and
   crews; writes richer actuals).
5. **Final v1 Acceptance**: full E2E against production configuration
   with the owner driving.

OPTIONAL / POST-V1 (not implementation authorization):

6. Android/ARCore provider expansion
7. Bluetooth laser integrations
8. RGB metric-depth research with ground-truth calibration
9. 1build live material pricing
10. HUD ZIP-CBSA completion
11. Advanced analytics / Tableau or another BI layer
12. Marketplace / public signup (currently excluded by design)

## 15. Next recommended phase

**OWNER DATABASE + ADMIN TRAINING.** The database and admin foundation is
built, automated, and tested, but it has so far been operated by the
assistant. Before physical-device complexity is added, the owner should
personally understand and operate the system: run the commands, read the
tables, manage users and prices, and practice the backup/restore and
migration flow. Everything needed already exists (runbook, schema docs,
admin surfaces, this handoff).

## 16. Owner training checklist

DATABASE FUNDAMENTALS (read section 4 until each term is comfortable)

- [ ] database
- [ ] table
- [ ] row
- [ ] column
- [ ] primary key
- [ ] foreign key
- [ ] index
- [ ] constraint
- [ ] schema
- [ ] migration
- [ ] Alembic

DATABASE OPERATIONS (all commands in section 5)

- [ ] locate `instance\buildersim.sqlite`
- [ ] run `flask db-status` and read every line
- [ ] list tables (CLI or /admin/database)
- [ ] inspect one table's schema (`.schema users` or db-schema)
- [ ] run three safe SELECT queries from section 5
- [ ] create a backup with `flask db-backup`
- [ ] verify the backup file exists in `instance\Backups\`
- [ ] explain what "current = head" means on /admin/database
- [ ] run `flask db-upgrade` and confirm it backed up first
- [ ] say out loud when NOT to edit SQLite directly (bid_revisions,
      actuals, history, tokens, users: never by hand)

APPLICATION ADMIN

- [ ] create an admin with `flask admin-create`
- [ ] reset a password with `flask admin-reset-password`
- [ ] log in and tour every admin card
- [ ] invite an end user and find the link in the dev outbox
- [ ] open the link, set a password, see the portal as that user
- [ ] disable and reactivate that user
- [ ] browse /admin/database and read three tables
- [ ] add a Price Book entry (confirmed, with cost and date)
- [ ] update a price and find the prior value in its history
- [ ] change a Setting and confirm it persists after restart
- [ ] create a job, import or scan measurements, confirm them
- [ ] read the lineage page for that job
- [ ] Reprice and read the delta
- [ ] open an old revision and confirm it did not change
- [ ] record an actual and read the estimate-vs-actual panel
- [ ] read /admin/analytics and name one UNAVAILABLE metric and why
- [ ] send a message to the end user and find its delivery status

## 17. File map (open these in VS Code)

| Area | Path |
|---|---|
| Engine (pure domain; never imports web/DB) | `engine/` (models in `engine/models/`, providers in `engine/providers/`) |
| Web application | `webapp/` |
| ORM models (all 16 tables) | `webapp/models.py` |
| DB core / session / FK pragma | `webapp/db.py` |
| Migrations | `webapp/migrations/versions/` (+ `alembic.ini`) |
| App factory, config, security headers | `webapp/__init__.py` |
| Security primitives (hashing, tokens, CSRF, decorators) | `webapp/security.py` |
| Job store / revisions / reprice | `webapp/services/jobs.py` |
| Users / invitations / reset | `webapp/services/users.py` |
| Email providers | `webapp/services/emailer.py` |
| Price book service | `webapp/services/pricebook.py` |
| Settings service | `webapp/services/settings.py` |
| Measurement providers + registry + ingestion | `webapp/services/measurement.py` |
| Estimate-vs-actual | `webapp/services/comparison.py` |
| Analytics + export allowlists | `webapp/services/analytics.py` |
| Routes | `webapp/routes/` (auth, admin, api, jobs, measure, pages, portal) |
| Templates | `webapp/templates/` |
| Owner CLI | `webapp/cli_admin.py` |
| Tests (266) | `tests/` |
| Schema reference + ER diagram | `docs/database/schema.md` |
| Owner runbook | `docs/database/runbook.md` |
| Export data dictionary | `docs/database/data-dictionary.md` |
| Design specs | `docs/superpowers/specs/` |
| Implementation plans | `docs/superpowers/plans/` |
| Handoffs (this file and its predecessors) | `docs/handoff/` |

## 18. Vault note

The Manors.ai Obsidian project (overview and the dated checkpoints under
`01 Projects/manors.ai/ai-docs/`) already records every milestone through
the runway merge, including the final master hash. This handoff lives in
the repository on purpose; the vault points at `docs/handoff/` rather than
duplicating it.
