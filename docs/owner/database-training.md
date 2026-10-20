# Owner Training: The BuilderSim Database

Status: READY FOR OWNER. Work through this at your own pace; every example
uses YOUR real application, not textbook abstractions. Nothing in the labs
can damage your data (Lab 7 makes a backup before you touch anything
else anyway).

## Owner Database Training: Resume Here

Where you paused (2026-09-01): Lesson 1 (what the database file is,
tables, rows, columns) was completed conceptually, and Lesson 2
(primary keys, foreign keys, users to jobs) was delivered with its
teach-back still open. NEXT: answer the Lesson 2 teach-back, then
continue with the read-only join below and Lab 6.

Exact command to resume (read-only, cannot change anything), from
`C:\Users\Admin\Projects\buildersim`:

```
sqlite3 "file:instance/buildersim.sqlite?mode=ro"
```

then:

```sql
SELECT jobs.name, users.email
  FROM jobs LEFT JOIN users ON users.id = jobs.owner_user_id;
```

Expected CONCEPT (not a promised output): each job paired with its
owner's email, or an empty owner where no customer is assigned; the
pairing exists purely because jobs.owner_user_id stores a users.id.
Teach-back you still owe: if a job's owner_user_id is 2, what does the
database know, and what would NULL mean instead?

Sources of truth this document draws from: `docs/database/schema.md`
(exact columns), `docs/database/runbook.md` (exact commands), and the live
application at `/admin/database`.

## Part 1: The ideas, in plain language, using YOUR data

**Database.** One file, `instance\buildersim.sqlite`, holding everything
BuilderSim saves: users, jobs, measurements, bids, prices, messages. Copy
that file and you have copied your whole business state.

**SQLite.** The database engine that reads and writes that file. No
server, no service, no password on the file itself (the application layer
does authentication). It is the most widely deployed database on earth and
is exactly right for a single-operator tool.

**Table.** One kind of record. Your database has 22 tables (21 domain
tables plus Alembic's one bookkeeping table). `users` holds accounts;
`jobs` holds jobs; `bid_revisions` holds sealed bids.

**Row.** One record. When you invited `customer@accept.test`, that created
one row in `users`.

**Column.** One field every row of a table has. `users.email` is a column;
every user row has an email.

**Schema.** The complete shape: which tables exist, their columns, and
the rules on them. Read it any time with `flask db-schema` or in
`docs/database/schema.md`.

**Primary key (PK).** The column that uniquely identifies a row. Every
BuilderSim table has an integer `id` PK (except `app_settings`, keyed by
its `key` string, and `alembic_version`).

**Foreign key (FK).** A column holding another table's PK, creating a
relationship the database ENFORCES. Real examples from your schema:

- `jobs.owner_user_id` points at `users.id`: which customer owns the job.
  If the user is deleted, the job survives with ownership cleared
  (ON DELETE SET NULL): you never lose a job by deleting an account.
- `measurements.job_id` points at `jobs.id`: a measurement belongs to
  exactly one job. Deleting a job deletes its measurements
  (ON DELETE CASCADE) because a measurement without its job is meaningless.
- `bid_revisions.job_id` points at `jobs.id` the same way; and
  `bid_revisions.parent_revision_id` points at ANOTHER revision row, which
  is how a repriced bid remembers what it was repriced from.
- `auth_tokens.user_id` points at `users.id`: an invitation link belongs
  to the person it was issued for.

Foreign keys are switched ON for every connection (SQLite ships with them
off; BuilderSim refuses to run that way). The database itself will reject
a measurement pointing at a job that does not exist.

**Index.** A lookup structure making certain reads fast, like a book
index. Example: `ix_actuals_job` makes "all actuals for job 7" fast.

**Constraint.** A rule the database enforces so bad data cannot even be
saved. Real examples: `users.email` must be lowercase and unique;
`measurements.value` must be positive; `bid_revisions.revision_number`
must be at least 1 and unique per job; a user's role must be `admin` or
`end_user`, nothing else.

**Relationship.** The web the FKs build. One user has many jobs; one job
has many measurements, work items, revisions, and actuals; one revision
may have one parent revision. Lab 6 walks this chain by hand.

**Migration.** A scripted change to the schema. When the price book
gained its history table, that was a migration, written once and applied
to every copy of the database in the same order.

**Alembic.** The tool that tracks and applies migrations. It keeps one
tiny table, `alembic_version`, holding the id of the last migration
applied.

**Migration current vs head.** "Current" is where YOUR database file is;
"head" is the newest migration in the code. When they match, your
database shape matches the application. `/admin/database` shows both and
says MIGRATION PENDING when they differ.

**Backup.** A timestamped copy of the file in `instance\Backups\`.
BuilderSim makes one automatically before migrating a non-empty database;
you can make one any time with `flask db-backup`.

**Restore.** Stop the app, copy the chosen backup over
`instance\buildersim.sqlite`, start the app (it migrates forward again if
needed, backing up first). This flow has been exercised for real.

**ORM and SQLAlchemy.** The Python layer that turns rows into objects.
`webapp/models.py` defines every table once; SQLAlchemy reads and writes
the rows. You never need to touch it to operate the product, but that
file is the schema's single source in code.

## Part 2: The 22-table tour

For each table: what it stores, an example row (conceptually), its
connections, whether you should EVER edit it directly, where it appears
in the admin UI, and one safe query to try.

### users
Accounts. Example: `id 2, email customer@accept.test, role end_user,
status active, verified 2026-08-31`. Connects to: almost everything (jobs
owned, tokens, messages). Direct edits: NEVER (password hashes and
session epochs live here; use the Users admin page or the CLI). UI:
/admin/users.
A customer who deletes their own account becomes a TOMBSTONE row:
status disabled, no password hash, and an anonymized email like
`deleted-<id>@account.invalid`. The row stays so their jobs and your
message history stay consistent; only the personal identifier and all
access are gone. Spot them with:
```
SELECT id, email, status FROM users WHERE email LIKE 'deleted-%';
```
```
SELECT id, email, role, status, verified_at FROM users;
```

### auth_tokens
One-time invitation/reset links, stored ONLY as digests: a database read
cannot mint a working link. Connects to users. Direct edits: NEVER. UI:
none (by design); the dev outbox shows the links themselves.
```
SELECT user_id, purpose, issued_at, expires_at, consumed_at FROM auth_tokens;
```

### messages
Every admin-to-user message (the audit record). Connects to users and
optionally jobs. Direct edits: avoid (it is an audit trail). UI:
/admin/communications and each user's page.
```
SELECT user_id, kind, subject, created_at FROM messages ORDER BY id DESC;
```

### email_events
Every outbound email attempt with the provider's honest outcome
(sent/failed, never invented delivery). Connects to messages. Direct
edits: avoid. UI: /admin/communications status column; bodies in the dev
outbox.
```
SELECT to_email, template, status, provider, created_at FROM email_events;
```

### jobs
The jobs themselves. Example: `kitchen-smith, Kitchen remodel - Smith,
97201, status bid, owned by user 2`. Connects to: users (owner) and every
per-job table. Direct edits: avoid; use the app. UI: /jobs/ and the
dashboard.
```
SELECT public_id, name, status, owner_user_id FROM jobs;
```

### job_settings
The working estimating settings each job was created with (overhead,
margin, burden, staleness windows). One row per job. Direct edits: avoid.
UI: reflected in each estimate's roll-up.
```
SELECT job_id, overhead_method, target_margin_pct FROM job_settings;
```

### measurements
Measured dimensions with FULL provenance: value, unit, source, method,
capture time, confidence, verification status. Connects to jobs and
capture_sessions. Direct edits: NEVER (provenance is the product). UI:
each job's Measure page and Lineage page.
```
SELECT key, value, unit, method, confidence, verification_status
  FROM measurements WHERE job_id = 1;
```

### work_items
The scope lines (which assembly, which inputs). Connects to jobs. Direct
edits: avoid. UI: the estimate page.
```
SELECT job_id, assembly_id, name FROM work_items;
```

### bid_revisions
THE PROMISES. Immutable sealed snapshots of every priced pass: the full
engine output frozen at bid time, plus denormalized totals. Connects to
jobs and parent revisions. Direct edits: NEVER, under any circumstance;
the whole reproducibility guarantee lives here. UI: each job's Revisions
page.
```
SELECT job_id, revision_number, reason, price, total, priced_on
  FROM bid_revisions ORDER BY job_id, revision_number;
```

### material_price_observations
Observed CANDIDATE prices (a quote you saw, a supplier CSV row, later
live provider data). Never an estimating price by itself: only your
explicit Accept in Price Intelligence writes the book. NULL delivery or
fees means UNKNOWN, a named gap, never free. Direct edits: avoid; use
/price-intelligence. UI: Price book, Price Intelligence.
```
SELECT sku, provider, unit_price, uom, delivery_cost, accepted_at
  FROM material_price_observations ORDER BY observed_at DESC;
```

### provider_events
Diagnostics for external price providers: validation successes and
honestly categorized failures (not configured, malformed, and so on).
Append-only; never contains secrets. Direct edits: avoid. UI: the
Provider validation page's health panel.
```
SELECT provider, kind, category, created_at FROM provider_events
  ORDER BY id DESC;
```

### price_book
Your CURRENT price per SKU with supplier, quote date, confidence, and an
active flag. Connects to its history. Direct edits: avoid; the Price Book
UI snapshots history for you. UI: /price-book.
```
SELECT sku, item, cost, supplier, quoted_on, confidence, active
  FROM price_book ORDER BY sku;
```

### price_book_history
Append-only prior values of every price change (what, who, when, why).
Direct edits: NEVER. UI: each price's detail page.
```
SELECT sku, change, cost, changed_at, note FROM price_book_history
  ORDER BY changed_at DESC;
```

### price_cache
Reserved cache for live pricing providers; empty until those exist.
Direct edits: safe to clear, nothing depends on it. UI: none.
```
SELECT COUNT(*) FROM price_cache;
```

### capture_sessions
One row per measurement-provider interaction: which provider, who
operated it, what device, honest completed/failed status, and the
idempotency reference that stops duplicate submissions. Connects to jobs
and measurements. Direct edits: avoid. UI: /admin/measurement-providers.
```
SELECT provider_id, provider_type, status, accepted_count, started_at
  FROM capture_sessions ORDER BY id DESC;
```

### device_credentials
Credentials for capture devices (a phone or scanner talking to the
device API). The secret is shown exactly once at creation; only a
SHA-256 digest is stored, scope is measurements:ingest only, and a
device token can never log into the web application. Direct edits:
NEVER; use /admin/devices to create and revoke. UI: /admin/devices.
```
SELECT public_id, label, scope, created_at, revoked_at FROM device_credentials;
```

### crew_members
Your crew roster: name, trade, SOC code, active flag. Connects to
schedule assignments. Direct edits: avoid; use the Crews admin page.
UI: /admin/crews.
```
SELECT name, trade, soc_code, active FROM crew_members;
```

### schedule_blocks
Planned work blocks per job (date, optional start/end time, status,
notes) plus the ACTUAL started/completed timestamps recorded when you
press Start work and Mark completed. The plan fields never change when
work is recorded; planned time and actual time stay separate. Direct
edits: avoid. UI: /schedule (week view) and each job's Schedule page.
```
SELECT job_id, work_date, start_time, end_time, status,
       actual_started_at, actual_completed_at FROM schedule_blocks;
```

### schedule_assignments
Which crew members are assigned to which block (one row per pairing,
unique per pair). Direct edits: avoid. UI: the job Schedule page.
```
SELECT block_id, crew_member_id FROM schedule_assignments;
```

### actuals
Append-only facts about what the job REALLY took (labor hours, material
quantities, known costs). Connects to jobs, optionally revisions and the
recording user. Direct edits: NEVER (facts are facts). UI: each job's
Actuals page.
```
SELECT kind, soc_code, sku, value, unit, recorded_on FROM actuals;
```

### app_settings
Application settings groups stored as JSON (business identity, estimating
defaults, burden defaults, staleness windows). Direct edits: avoid; the
Settings page validates for you. UI: /settings.
```
SELECT key FROM app_settings;
```

### alembic_version
One row: the migration your database is at. Direct edits: NEVER. UI:
/admin/database shows it as "Alembic current".
```
SELECT * FROM alembic_version;
```

## Part 3: The labs

Run everything from `C:\Users\Admin\Projects\buildersim`.

**LAB 1: Locate the database.** Open the folder `instance\` in Explorer.
The file is `buildersim.sqlite`. Note its size and modified time. That
file IS the business.

**LAB 2: db-status.**
```
.venv\Scripts\python -m flask --app webapp db-status
```
Read every line: the path, current vs head (they should match), the
foreign-keys pragma (should be 1), and each table's row count.

**LAB 3: The admin view.** Start the app
(`.venv\Scripts\python -m flask --app webapp run`), log in, open
/admin/database. Same information, plus health, purposes, and read-only
browsing. Click Browse on `users` and on `bid_revisions`.

**LAB 4: Open SQLite safely.**
```
sqlite3 instance\buildersim.sqlite
```
Safety habit: for inspection sessions, you can open read-only:
`sqlite3 "file:instance/buildersim.sqlite?mode=ro"`. Type `.tables` and
`.quit` to exit.

**LAB 5: SELECT queries.** In sqlite3, run three queries from the table
tour above (users, jobs, price_book are good first picks). SELECT never
changes anything.

**LAB 6: Follow a job across tables.** Pick a job id from
`SELECT id, public_id, name, owner_user_id FROM jobs;` then, using that
id everywhere:
```
SELECT email FROM users WHERE id = (SELECT owner_user_id FROM jobs WHERE id = ?);
SELECT key, value, verification_status FROM measurements WHERE job_id = ?;
SELECT assembly_id, name FROM work_items WHERE job_id = ?;
SELECT revision_number, reason, price FROM bid_revisions WHERE job_id = ?;
SELECT work_date, status, actual_started_at FROM schedule_blocks WHERE job_id = ?;
SELECT kind, value, unit FROM actuals WHERE job_id = ?;
```
You just walked users to jobs to measurements to work_items to
bid_revisions to schedule_blocks to actuals: the whole story of one job.

**LAB 7: Backup.**
```
.venv\Scripts\python -m flask --app webapp db-backup
```
Then look in `instance\Backups\` and confirm the timestamped file exists
and its size roughly matches the live file.

**LAB 8: Current = head.** Run db-status again and say out loud what
"alembic current" and "alembic head" mean and why they match.

**LAB 9: Understand db-upgrade.**
```
.venv\Scripts\python -m flask --app webapp db-upgrade
```
On an up-to-date database it backs up nothing and reports head. When a
future update ships new migrations, THIS command (or simply starting the
app) applies them, always writing a `-pre-migration` backup first. That
backup saved the development database once already, for real.

**LAB 10: What never gets hand-edited.** Recite: `bid_revisions` (the
promises), `actuals` (the facts), `price_book_history` (the lineage),
`auth_tokens` and `users` (the security), `alembic_version` (the
bookkeeping). Everything you legitimately need to change has an admin
page or a CLI command that changes it SAFELY.
