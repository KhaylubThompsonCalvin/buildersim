# BuilderSim Database and Operations Runbook

Exact commands for the owner. Run everything from the repository root:
`C:\Users\Admin\Projects\buildersim`. Never put a real password on the
command line; the admin commands prompt without echoing.

## Start the app

```
.venv\Scripts\python -m flask --app webapp run
```

Development mode seeds the demo dataset and uses the outbox email
provider (nothing leaves the machine). The database is created and
migrated automatically on first run.

## Open the database (CLI / direct SQLite)

The file lives at `instance\buildersim.sqlite`.

```
sqlite3 instance\buildersim.sqlite
```

If sqlite3 is not installed, every inspection below also works through the
Flask commands or the /admin/database page.

## List tables

```
.venv\Scripts\python -m flask --app webapp db-status
```
or in sqlite3: `.tables`

## View schema

```
.venv\Scripts\python -m flask --app webapp db-schema
```
or in sqlite3: `.schema users` (any table name)

## View a table / query data (sqlite3)

```
SELECT * FROM jobs;
SELECT id, email, role, status, verified_at FROM users;
SELECT job_id, revision_number, reason, price, total, priced_on
  FROM bid_revisions ORDER BY job_id, revision_number;
SELECT key, label, value, unit, method, confidence, verification_status
  FROM measurements WHERE job_id = 1;
```

## Inspect migration version and history

```
.venv\Scripts\python -m flask --app webapp db-status
.venv\Scripts\python -m alembic history
```
(alembic reads `alembic.ini`; set `BUILDERSIM_DATABASE` to point the
history/current commands at a specific file)

## Inspect indexes and foreign keys (sqlite3)

```
PRAGMA index_list('users');
PRAGMA foreign_key_list('measurements');
PRAGMA foreign_keys;      -- 1 while the app is connected
```

## Create a backup

```
.venv\Scripts\python -m flask --app webapp db-backup
```

Backups land in `instance\Backups\` with a timestamp. Migrations of a
non-empty database create a `-pre-migration` backup automatically.

## Restore from a backup

1. Stop the app.
2. Copy the chosen file from `instance\Backups\` over
   `instance\buildersim.sqlite`.
3. Start the app; it will migrate forward again if needed (making another
   backup first).

## Create the administrator

```
.venv\Scripts\python -m flask --app webapp admin-create
```

Prompts for email, then password twice (hidden). Stores only an Argon2id
hash. Run this in a real terminal window (the hidden prompt reads the
console directly, so it cannot be piped).

## Reset a password

```
.venv\Scripts\python -m flask --app webapp admin-reset-password
```

Works for any account and invalidates that account's existing sessions.

## Configure development email

Nothing to configure: the default provider is the outbox. Inspect
generated invitations, verification links, reset links, and messages at
`/admin/outbox` (admin login required; the page does not exist in
production).

## Configure production email (SMTP)

Set environment variables before starting the app; never commit them:

```
BUILDERSIM_ENV=production
BUILDERSIM_TRUSTED_HOSTS=yourdomain.example
BUILDERSIM_SECRET_KEY=<generated once, kept secret>
BUILDERSIM_EMAIL_PROVIDER=smtp
BUILDERSIM_SMTP_HOST=...
BUILDERSIM_SMTP_PORT=587
BUILDERSIM_SMTP_USERNAME=...
BUILDERSIM_SMTP_PASSWORD=...
BUILDERSIM_SMTP_SENDER=no-reply@yourdomain.example
```

Production refuses to boot with the outbox provider or without trusted
hosts, and delivery status is recorded exactly as the SMTP server reports
it.

## Upgrade the schema

```
.venv\Scripts\python -m flask --app webapp db-upgrade
```

Backs up first, then migrates to head. The full schema reference is
`docs/database/schema.md`.

## Query prices, settings, actuals, sessions (sqlite3)

```
SELECT sku, item, cost, supplier, quoted_on, confidence, active
  FROM price_book ORDER BY sku;
SELECT sku, change, cost, changed_at, note FROM price_book_history
  ORDER BY changed_at DESC;
SELECT key, value_json FROM app_settings;
SELECT kind, soc_code, sku, value, unit, recorded_on FROM actuals
  ORDER BY id DESC;
SELECT provider_id, provider_type, status, accepted_count, started_at
  FROM capture_sessions ORDER BY id DESC;
```

## Analytics exports (browser, admin login)

```
/admin/analytics
/admin/analytics/export/jobs.csv
/admin/analytics/export/revisions.csv
/admin/analytics/export/measurements.csv
/admin/analytics/export/actuals.csv
/admin/analytics/export/price_book.csv
/admin/analytics/export/capture_sessions.csv
```

Field classifications: docs/database/data-dictionary.md. Exports are
read-only and allowlisted; identity, token, and message tables are never
exportable.

## Measurement ingestion API (future native clients)

```
POST /api/jobs/<slug>/measurements
Headers: session cookie + X-CSRF-Token
Body: {"provider_id": "external-fixture", "client_ref": "scan-uuid",
       "device_info": "...", "measurements": [
         {"key": "wall_a.length", "label": "Wall A - length",
          "value": "12.5", "unit": "ft", "method": "lidar_roomplan"}]}
```

Submissions are idempotent on client_ref and always land UNVERIFIED.

## Devices, crews, schedule (sqlite3)

```
SELECT label, public_id, scope, created_at, expires_at, revoked_at,
       last_used_at, use_count FROM device_credentials;
SELECT name, trade, soc_code, active FROM crew_members;
SELECT work_date, start_time, end_time, status, notes
  FROM schedule_blocks ORDER BY work_date;
```

## Production commands

```
.venv\Scripts\python -m flask --app webapp serve --port 8080   (waitress)
.venv\Scripts\python -m flask --app webapp email-status
curl http://127.0.0.1:8080/healthz
```

Full production runbook: docs/owner/production-deployment.md.
Owner tour: .venv\Scripts\python scripts\owner_tour.py
