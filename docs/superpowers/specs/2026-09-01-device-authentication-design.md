# Device Authentication Design (Measurement Capture Clients)

Dated 2026-09-01. Closes the known limitation recorded in the
current-state handoff: the measurement ingestion API rides the admin
browser session, which a native capture app cannot use.

## Threat model and goals

A capture client (future RoomPlan/ARCore/laser app) must be able to
submit measurement EVIDENCE and nothing else. If its credential leaks,
the blast radius must be: unverified measurements appear on jobs until
the credential is revoked. It must never read data, never confirm
measurements, never touch estimates, users, prices, or settings.

## Credential model

- Admin registers a device client with a human label ("Khaylub iPhone").
- The server generates a bearer token shown EXACTLY ONCE:
  `bsd_<credential_id>.<secret>` where credential_id is a random public
  identifier (for O(1) lookup and audit naming) and secret is a 256-bit
  urlsafe value.
- The database stores only the SHA-256 digest of the secret (the same
  primitive as invitation/reset tokens; no custom cryptography). Lookup
  by credential_id, then constant-time digest comparison.
- Revocable instantly (revoked_at); optional expiry (expires_at); audit
  metadata (created_by, created_at, last_used_at, use_count).

## Scope and authorization

- One scope exists today: `measurements:ingest`. The scope column is
  CHECK-constrained so future scopes are deliberate schema decisions.
- Job binding: BuilderSim is a single-operator business application; a
  registered device is the contractor's own instrument, so an active
  ingestion credential may submit to any of the business's jobs. This is
  a documented decision, not an accident: per-job binding would add
  ceremony without a matching threat (the credential can only add
  unverified evidence, which the confirm gate ignores until a human
  acts). Multi-tenant deployments would revisit this.
- A device credential is NEVER a login: it authenticates only the
  device API blueprint, cannot obtain a session, and no session can be
  minted from it.

## Transport and CSRF

Device endpoints authenticate via the Authorization header only. They
carry no cookies and no ambient credentials, so CSRF does not apply to
them (CSRF protects cookie-authenticated endpoints; the session-based
ingestion API keeps its CSRF check unchanged).

## Errors and enumeration

Missing, malformed, unknown, revoked, and expired credentials all
answer the same generic 401. Wrong scope answers 403. Validation
failures answer 400 with named field errors (safe: they describe the
caller's own payload). Unknown jobs answer 404.

## Rate limiting

Per-credential in-process window (60 submissions per 5 minutes),
matching the existing login-throttle approach and its documented
limitation (resets on restart; durable enough for a single-node app).

## Endpoint

`POST /api/device/v1/jobs/<slug>/measurements` with the same strict
body contract as the session ingestion API (provider_id, client_ref,
device_info, measurements[]), the same validator, the same idempotency
on client_ref, and the same production rules (simulated providers
rejected). Results land UNVERIFIED, always.

## Admin surface

`/admin/devices`: list credentials with label, scope, created, expiry,
last use, use count, and revoked state; create (token shown once, on
that response only); revoke. No credential secret is ever displayable
after creation, including to admins.
