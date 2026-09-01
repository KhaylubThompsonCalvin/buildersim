# Authentication and Recovery Audit (2026-09-01)

Implementation compared against the OWASP Forgot Password Cheat Sheet,
the OWASP Authentication Cheat Sheet, and NIST SP 800-63B intent.
Verified by tests/test_auth_email.py, tests/test_password_recovery.py,
tests/test_signup.py, and scripts/auth_acceptance.py (73 checks).

## ALREADY SATISFIED (verified, not newly built)

- Consistent generic response for existent, pending, admin, and
  non-existent emails on reset requests; no role ever named.
- Tokens: secrets.token_urlsafe(32) (CSPRNG, 256-bit), user-bound,
  purpose-bound, time-limited (reset 2h, verify 2d, invite 7d),
  single-use, digest-only storage (SHA-256), reissue revokes priors.
- No auto-login after reset; normal login required (OWASP-preferred).
- All sessions invalidated on reset via session_epoch bump; same intent
  in the CLI emergency path.
- Passwords: Argon2id only, never logged, emailed, displayed, or in
  URLs; minimum 10 characters with confirmation.
- Reset requests never lock an account (no reset-driven DoS).
- CSRF on every cookie-authenticated mutation; open-redirect
  neutralization on next targets.
- One reset implementation shared by every role; admins recover through
  the same public Forgot password flow, role untouched.

## WAS MISSING, NOW IMPLEMENTED

- Password-changed security notice after a successful web reset
  (template password_changed, via the existing EmailProvider, dev
  outbox locally, never contains the password, sent only on genuine
  change).
- Rate limiting on POST /auth/forgot (same per-IP window as login and
  signup, 20 per 15 minutes, generic 429).

## NEEDS VERIFICATION, NOW VERIFIED

- Admin recovery end to end through the public flow (test + Playwright).
- Cross-browser session invalidation on reset (live two-context proof).
- Reset changes authentication material ONLY: email, role, status,
  verified_at, public_id, and job ownership all proven unchanged.

## Honest residual risks (accepted, documented)

- Timing: a reset request for a real account does token and email work
  that an unknown email skips, and login verifies Argon2 only for real
  accounts. A patient attacker measuring latency could infer existence.
  OWASP rates this low; deliberately NOT padded with fake work to keep
  the code simple. Revisit if the product ever becomes multi-tenant
  public SaaS.
- The per-IP throttle is in-process and per-worker (same note as the
  signup review); a reverse-proxy limit is the production answer.
- Emergency recovery is the local CLI (flask admin-reset-password),
  physical-access-only by design, never exposed in the web UI.
