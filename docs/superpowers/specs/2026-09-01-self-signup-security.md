# Self-Service Signup: Design and Security Review (2026-09-01)

Scope: the public Create account flow at /auth/signup that creates
verified END-USER accounts. Status: implemented and tested
(tests/test_signup.py, scripts/signup_acceptance.py, owner tour
section 16).

## Design in one paragraph

Signup collects email, password, and confirmation. The server creates a
pending end_user row with the Argon2id hash set immediately, issues a
single-use verification token (purpose "verify", 2-day TTL, SHA-256
digest storage, prior links revoked on reissue), and emails the link
through the existing EmailProvider (dev outbox in development). The
account cannot log in until the link is consumed, which flips it to
active and stamps verified_at. No schema change was needed: the
"verify" purpose and the invited/active/disabled status model already
existed.

## Threats considered and their answers

- Role escalation / mass assignment: the route reads only email,
  password, confirm; self_register hardcodes role="end_user". Injected
  role/status fields are ignored (tested).
- Existing-account takeover: an active, disabled, admin, or
  admin-invited account is never modified and never gets a verify
  token; the response is identical either way (no enumeration). The one
  retry path is a prior UNVERIFIED self-signup, where the newest
  attempt replaces the password and link; that is safe because only the
  mailbox owner can ever activate, and it prevents an email squatter
  from locking out the real owner.
- Duplicate races: users.email is UNIQUE at the database level; a
  losing racer gets the generic response.
- CSRF: the global before-request check covers /auth/signup POST.
- Password exposure: never logged, never in URLs, never emailed,
  Argon2id hash only; minimum 10 characters, confirm required.
- Token replay: single use, purpose-bound both directions (an invite
  token cannot verify, a verify token cannot accept), expiring,
  digest-only storage (tested).
- Open redirect: signup takes no next parameter.
- XSS: values render through Jinja autoescaping; the only reflected
  value is the normalized email on the confirmation page.
- Rate abuse: signup shares the per-IP in-process window (20 requests
  per 15 minutes) used for unknown-email login attempts and answers
  429 beyond it (tested).

## Honest remaining production considerations

- The per-IP throttle is in-process and per-worker; a determined
  distributed abuser could still create many pending accounts. If that
  happens in production, options are a reverse-proxy rate limit, an
  allowlist mode, or a CAPTCHA (deliberately NOT added: no paid or
  third-party dependency without an owner decision).
- Verification emails require real SMTP in production: OWNER CREDENTIAL
  REQUIRED, unchanged.
- Pending accounts that never verify accumulate as rows with tokens
  that expire in 2 days; harmless, but a periodic cleanup could be
  added later if volume warrants it.
