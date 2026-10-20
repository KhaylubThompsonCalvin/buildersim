# Production Deployment Runbook

Status: everything software-side is READY; actually going live is
OWNER CREDENTIAL REQUIRED (a host, a domain, and an SMTP account) and
must not happen without your explicit decision. Nothing in this document
has been deployed anywhere.

## The shape of a deployment

- One machine (or small VM) running the app under **waitress** (the
  production WSGI server, installed via the `prod` extra and started with
  `flask serve`).
- A reverse proxy (Caddy or nginx) in front terminating **HTTPS** and
  forwarding to waitress on localhost. The app assumes HTTPS in
  production: session cookies are marked Secure and will not work over
  plain HTTP.
- The SQLite database on local disk with `instance/Backups/` retained
  (and ideally copied off-machine on a schedule).

## Environment configuration (all of it)

```
BUILDERSIM_ENV=production
BUILDERSIM_TRUSTED_HOSTS=yourdomain.example        (comma-separated)
BUILDERSIM_SECRET_KEY=<64 hex chars, generated once, stored as a secret>
BUILDERSIM_DATABASE=/srv/manors/instance/buildersim.sqlite   (optional)
BUILDERSIM_EMAIL_PROVIDER=smtp
BUILDERSIM_SMTP_HOST=...
BUILDERSIM_SMTP_PORT=587
BUILDERSIM_SMTP_USERNAME=...
BUILDERSIM_SMTP_PASSWORD=...                        (secret store only)
BUILDERSIM_SMTP_SENDER=accounts@yourdomain.example
BUILDERSIM_SMTP_SENDER_NAME=Manors.ai              (optional From name)
BUILDERSIM_SMTP_USE_TLS=true                        (default true)
BUILDERSIM_BASE_URL=https://yourdomain.example      (origin in email links)
```

Provider setup, domain verification (SPF/DKIM), and local testing are
covered step by step in docs/owner/email-setup.md.

Fail-safe behavior (tested): production REFUSES to boot without trusted
hosts, refuses the development outbox provider, rejects requests for
untrusted Host headers, marks cookies Secure, disables the demo seed and
ribbon, and makes every simulated measurement provider unavailable.

Generate the secret key once: `python -c "import secrets; print(secrets.token_hex(32))"`
and keep it in your host's secret store, never in a file in the repo.

## First boot

```
pip install -e ".[web,prod]"
flask --app webapp db-upgrade        (creates + migrates the database)
flask --app webapp admin-create      (interactive, hidden prompts)
flask --app webapp email-status      (confirm SMTP settings are present)
flask --app webapp serve --port 8080
```

Point the reverse proxy at 8080. Verify `https://yourdomain/healthz`
returns `{"status": "ok", "database": true, "migrations_current": true}`.
Monitors should poll /healthz (it answers 503 when the database is
unreachable or migrations are behind).

## Deploying an update

1. `flask --app webapp db-backup` (belt and suspenders; migration also
   backs up automatically).
2. Pull the new code, `pip install -e ".[web,prod]"` if deps changed.
3. Restart the serve process. Startup migrates to head automatically,
   writing a pre-migration backup first.
4. Check /healthz.

## Rollback

1. Stop the server.
2. `git checkout <previous release commit>`.
3. Restore the matching database backup from `instance/Backups/` over
   the live file (schema must match the code you rolled back to; the
   pre-migration backup from the failed deploy is exactly that).
4. Start the server; check /healthz.

## Logging

Production boots with structured stderr logging (timestamp, level,
logger, message). Run waitress under your host's service manager
(systemd, NSSM on Windows) and let it capture stderr.

## Email

The provider interface is ready; `flask email-status` shows the
configuration state without printing secrets. Until real SMTP
credentials exist, no mail can leave: OWNER CREDENTIAL REQUIRED.
Delivery outcomes are recorded honestly per attempt in email_events.

## Production activation checklist (all OWNER CREDENTIAL REQUIRED)

Everything below is prepared software-side and tested locally; none of
it can be done without your accounts and approval:

1. Choose a host/VM provider and a public domain plan (OWNER DECISION).
2. Point DNS at the host; configure the reverse proxy and HTTPS.
3. Set the environment from the block above in the host's secret
   store, including BUILDERSIM_BASE_URL=https://your-public-origin so
   emailed links leave localhost behind.
4. First boot per this runbook (db-upgrade, admin-create,
   email-status, serve).
5. Verify https://yourdomain/healthz shows status ok, database true,
   migrations_current true, and email_provider smtp.
6. flask email-test to your own inbox from the production host.
7. Point an uptime monitor at /healthz (OWNER DECISION which one).
8. Decide the off-site backup cadence for instance/Backups/.

## What is deliberately NOT decided here

Host/provider choice, domain, backup off-siting cadence, and uptime
monitoring service: OWNER DECISION REQUIRED, all cheap to change later.
