# Manors.ai Handoff: V1 Owner Acceptance Phase (2026-09-01, end of day)

> SUPERSEDED by
> [2026-09-02-chatgpt-handoff-current.md](2026-09-02-chatgpt-handoff-current.md)
> (adds the 17-section tour, refreshed automated acceptance evidence,
> owner return package, and the acceptance-preparation documents).

SUPERSEDES [2026-09-01-chatgpt-handoff-v1-runway.md](2026-09-01-chatgpt-handoff-v1-runway.md)
(which supersedes the current-state handoff; keep both for background).
A fresh session should be able to resume from THIS document alone.

## 1. What Manors.ai / BuilderSim is

BuilderSim is the estimating and operations engine of Manors.ai:
construction estimating for a solo contractor. Flow: customer/job
capture, measurements (with provenance and a human confirm/correct
trust gate), engine-priced estimate, sealed immutable bid revisions,
client-safe proposal, scheduling/crews, field actuals, honest
analytics. Stack: Flask 3 + Jinja + HTMX (vendored), SQLAlchemy 2,
Alembic (SQLite), Argon2id auth, Playwright acceptance. The pure
engine/ package imports no web/database code (enforced by tests).

## 2. Non-negotiable engine rules

Never invent a number: unsourced values are EXCLUDED and named as
gaps, never zero-filled. Decimal-as-TEXT money. Every price/wage
carries source lineage (PriceRef: source, date, confidence). Sealed
revisions are immutable; Reprice is an explicit POST holding
quantities fixed. Proposals go through an allowlist serializer (no
internal economics can leak). Engine purity; no eval. Per-source
staleness windows (default 90 days, bls:oews 730). Unverified
measurements never reach the engine. No U+2014 em dash characters in
owner-controlled text, ever.

## 3. Current repository state (verified)

- Repo: `C:\Users\Admin\Projects\buildersim`
  (GitHub KhaylubThompsonCalvin/buildersim)
- Branch: **feat/v1-completion-runway**, HEAD
  `520d666dbc882b6723fe6d12b926a0fe70530766`, clean, matches origin,
  deliberately NOT merged (base: master `15cbbb8`).
- Migration current = head = `7f049272cc40`; 20 tables; no schema
  change in the recent features.
- **365 pytest passed, 0 failures**, 2 network tests deselected by
  design; 13 assemblies valid.

## 4. Completed V1 systems (automated-verified)

Engine + CLI; frontend experience; persistence/auth foundation; admin
workflows (users, invitations, communications, database admin, price
book with append-only history, settings, measurement providers,
actuals, analytics, crews, devices); scheduling with named conflicts
and honest actual timestamps; device capture contract
(device-capture/v1) with credentialed ingestion API; supplier CSV
price import; production-readiness software (waitress serve, fail-safe
boot, /healthz); owner tooling (16-section headed tour, training docs,
acceptance scripts); customer portal incl. the Account area.

## 5. Authentication state

Admin: CLI-created (admin-create), Argon2id, lockout, generic errors,
session-epoch invalidation; local emergency reset via
`flask admin-reset-password` (never in web UI). END_USER: public
Create account (server-fixed role end_user, role injection proven
inert), REQUIRED email verification before login (single-use,
purpose-bound, digest-stored tokens; newest link wins), resend
verification (backend /auth/resend plus visible buttons), Forgot
password works for BOTH roles through one flow (generic responses, no
enumeration; sessions die on reset; password-changed notice follows).
Self-service account deletion: see section 7.

## 6. Transactional email state

Provider: Resend over plain SMTP (no vendor lock-in). manors.ai is
verified for sending (owner added the DNS). Environment variable NAMES
(values live only in the gitignored repo-root `.env`, loaded
automatically, never overriding real env, skipped under TESTING):
BUILDERSIM_EMAIL_PROVIDER, BUILDERSIM_SMTP_HOST, BUILDERSIM_SMTP_PORT,
BUILDERSIM_SMTP_USERNAME, BUILDERSIM_SMTP_PASSWORD,
BUILDERSIM_SMTP_USE_TLS, BUILDERSIM_SMTP_SENDER,
BUILDERSIM_SMTP_SENDER_NAME, BUILDERSIM_BASE_URL (production origin
for emailed links; empty locally). Commands: `flask email-status`
(set/MISSING only), `flask email-test` (honest accepted/failed).
**Incident + safeguards:** stale dev-server processes once served
pre-SMTP code (outbox) while CLI used real SMTP; email_events exposed
it. Now /healthz reports the ACTIVE process's provider name, TESTING
apps and all demo/acceptance harnesses are pinned to the outbox
(automation can never send real mail), real-provider audit rows redact
token links, and missing SMTP settings fail loudly.
**Owner-verified so far:** test email AND a real signup verification
email physically arrived in Gmail; a real END_USER activated and
logged in; /healthz confirmed smtp on the live process.

## 7. END_USER portal

Nav: My jobs · Messages · Account. My jobs: own jobs only; job page
shows the client-safe proposal (or an honest pending state) and
job-scoped messages; 404 for other users' jobs. Messages: REAL
persisted admin-to-customer messages (customer sending not built).
Account: Profile (own email/status/member-since), Security (password
change routes to the one existing emailed reset flow), Data & Privacy
with Danger Zone Delete account. Deletion semantics: deactivate +
anonymize (NOT a cascade): requires current password + explicit
confirmation, CSRF, admins refused, only the logged-in user
targetable; confirmation email sent to the real address first; then
tokens revoked, email tombstoned (deleted-<id>@account.invalid),
password cleared, account disabled, all sessions dead. Contractor
records (jobs, messages, history) are retained and linked; the freed
address can re-register fresh. Rationale: messages.user_id is ON
DELETE CASCADE and job history is contractor property.

## 8. Owner training status

Interactive database/admin training paused at Lesson 2 (primary keys,
foreign keys, users to jobs joins; teach-back outstanding). Owner has
personally established admin credentials. Curriculum and labs:
docs/owner/database-training.md (all 20 tables) and admin-training.md;
headed tour: `scripts/owner_tour.py --pause` (16 sections).

## 9. Owner acceptance status

AUTOMATED COMPLETE: everything in section 4, plus acceptance scripts
(v1_acceptance 30 checks, auth_acceptance 75, signup_acceptance 44)
and the 365-test suite. OWNER VERIFIED: real SMTP delivery, real
signup verification, real END_USER activation and login, /healthz
provider check. OWNER PENDING: Account/Delete manual acceptance
(disposable test account; steps in
docs/owner/customer-account-area.md), real Forgot-password and
resend-verification mailbox checks, training continuation, headed
tour, full checklist docs/owner/v1-owner-acceptance.md, hardware
(OWNER DEVICE REQUIRED), hosting/HTTPS/production SMTP + BASE_URL
(OWNER CREDENTIAL REQUIRED), 1build decision, final human V1
acceptance, merge authorization.

## 10. Open items (path to V1 merge)

1. Owner manual acceptance: Account/Delete flow, then remaining
   real-email checks. 2. Training + tour + acceptance checklist.
3. Owner declares human V1 acceptance. 4. Owner authorizes merge of
feat/v1-completion-runway. Later, separately: deployment, hardware,
deferred portal work (job-detail enrichment, customer sending, in-app
change-password, data export), pricing decisions.

## 11. Next single action

Owner performs manual acceptance of the customer Account area and
Delete account flow using a DISPOSABLE owner-controlled END_USER test
account (exact steps in docs/owner/customer-account-area.md), then
the real-mailbox Forgot-password check. Do not go further in one step.

## 12. Operating style for the next session

Start with a brief "where we are"; identify ONE next action; provide
an exact Claude Code prompt when code work is needed; never make the
owner reconstruct context; owner training/configuration proceeds one
meaningful action at a time; always distinguish software-complete
from owner-verified; never merge without explicit owner authorization;
never reveal or request secrets (credentials go straight into the
local .env, never into chat).
