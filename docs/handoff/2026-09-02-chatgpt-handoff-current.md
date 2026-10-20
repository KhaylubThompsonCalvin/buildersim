# Manors.ai Handoff: Current State (2026-09-02)

> SUPERSEDED by
> [2026-09-03-chatgpt-handoff-pre-merge.md](2026-09-03-chatgpt-handoff-pre-merge.md)
> (the frozen V1 scope, the consolidated final owner acceptance
> package, and current pre-merge evidence).

SUPERSEDES [2026-09-01-chatgpt-handoff-v1-owner-acceptance.md](2026-09-01-chatgpt-handoff-v1-owner-acceptance.md).
A fresh session resumes from THIS document alone.

## 1. What this is

BuilderSim: construction estimating and operations for a solo
contractor under Manors.ai. Customer/job capture, measurements with a
human confirm/correct trust gate, engine-priced estimates, sealed
immutable bid revisions, explicit-only Reprice, client-safe proposals,
scheduling/crews, field actuals, honest analytics. Flask 3 + Jinja +
HTMX, SQLAlchemy 2, Alembic/SQLite, Argon2id, Playwright.

## 2. Non-negotiable rules

Never invent a number; unsourced values are named gaps, never zeros.
Decimal-as-TEXT money. PriceRef source lineage with per-source
staleness (default 90d, bls:oews 730d). Engine purity (engine/ imports
no Flask/SQLAlchemy/webapp; enforced by tests). No eval (whitelist
AST). Sealed revisions immutable. Proposal allowlist serializer.
Unverified measurements never reach the engine. Admin and END_USER
separated; public signup creates end_user only; verification required
before login. Secrets never in chat/Git/docs. No U+2014 characters.

## 3. Repository state (verified 2026-09-02)

Repo `C:\Users\Admin\Projects\buildersim` (GitHub
KhaylubThompsonCalvin/buildersim). Branch **feat/v1-completion-runway**
(NOT merged; merge is an owner decision). Latest feature commit: the
two-way messaging change of 2026-09-02. Migration
current = head = `10deb2c5bab1` (provider evidence and events
on efe240d24d43); 22 tables.
**427 pytest passed, 0 failures** (2 network tests deselected by
design); 13 assemblies; owner tour **17/17** sections self-checked
(section 16 now includes the two-way messaging demo); Playwright
acceptance all green (2026-09-03): v1 35/35 (now covering the
provider validation harness), signup + Account/Delete + messaging
60/60, auth 75/75
(docs/acceptance/2026-09-02-v1-automated-acceptance.md).

## 4. What is built (automated complete)

Everything software-side for V1: engine + lineage + packs;
persistence/auth; the full admin suite (users, invitations,
communications, database admin, price book + history, settings,
measurement providers, actuals, analytics, crews, devices, outbox);
END_USER signup/verification/resend/recovery; transactional email
software (Resend over plain SMTP, .env-configured, /healthz provider
visibility, TESTING and demos pinned to outbox, token-link redaction
in real-provider audit rows); scheduling with named conflicts and
honest actual timestamps; device-capture/v1 contract + credentialed
API; supplier CSV import; production-readiness software (waitress,
fail-safe boot, healthz, runbook + activation checklist); customer
portal: My jobs, two-way Messages (section 4b), Account (Profile,
Security via the one reset flow, Data & Privacy with Danger Zone
deletion: deactivate + anonymize, contractor records retained).

## 4b. Two-way messaging (added 2026-09-02, stakeholder request)

Customers send general messages from Messages and job-scoped messages
from their job page; admins reply through the existing user-page flow.
Direction is explicit in data (created_by_id == user_id marks
customer-authored; admin id or NULL marks contractor/system; legacy
rows classify correctly), so NO schema change was needed. Attribution
is server-side only (forged ids do nothing), job replies require
ownership (404), CSRF/length/emptiness enforced, XSS-safe, no email is
generated for customer messages (admin notification email = documented
future enhancement), and threads survive restart and tombstoning.
Owner guide: docs/owner/customer-messaging.md. 14 tests in
tests/test_messaging.py.

## 4c. Price Intelligence foundation (added 2026-09-03)

Admin-only /price-intelligence: observed CANDIDATE prices beside the
active book (new append-only material_price_observations table;
NULL = named gap, never zero). Deterministic comparison: NOT
COMPARABLE / UNIT-PRICE COMPARABLE / LANDED-COST COMPARABLE; landed
claims require quantity plus known delivery and fees for every
candidate, otherwise the strongest claim is "lowest observed
comparable unit price" with the blocker named. Explicit Accept writes
the book through the normal history service; sealed revisions never
move. Provider boundary with honest statuses: internal and supplier
CSV active; Lowe's (owner onboarding required), 1build (owner
decision), benchmark (reference-only) refuse to run unconfigured; env
var NAMES in docs/owner/price-intelligence.md. CSV imports now also
record accepted supplier_csv observations. 19 tests in
tests/test_price_intel.py; readiness notes in
docs/superpowers/specs/2026-09-03-price-intelligence-foundation.md.

## 4d. Admin journey + material credibility (added 2026-09-03)

The Today dashboard is now an action surface: real-data-only signals
(work blocks today, customer messages awaiting reply, prices past
their staleness window) each with a direct action link, rendered only
when nonzero; a journey strip for new installs (Customer > Job >
Measure > Estimate > Proposal > Schedule > Work > Actuals >
Analytics). Plain-language contextual help ("What does this mean?",
"Why this price?") explains needs-attention, confidence, sealed
estimates, margin/markup, lowest unit price, and landed cost in place;
copy is drawn from code behavior (docs/owner/admin-dashboard-guide.md).
Observations gained identity metadata (brand/model/UPC/pack/attributes,
migration efe240d24d43) and cautious matching (EXACT/STRONG/POSSIBLE
suggest-only; the explicit human link is what makes prices comparable;
unlinked rows never compare; no LLM identity). Deterministic
"Why this price?" evidence per candidate; CSV observations carry the
supplier reference and source filename. 1build verified live
2026-09-03 (API + widget, 3,000+ counties); backend API recommended
over widget when the owner decides; Lowe's portal still VERIFY AT
ONBOARDING (docs/owner/material-source-credibility.md).

## 4e. Provider validation harness (added 2026-09-03, later session)

Admin-only /price-intelligence/providers/validate: the safe path to
the FIRST real external provider. Provider-neutral ingestion pipeline
(RAW -> PARSE with named errors -> NORMALIZED candidate via verified
unit aliases only, no conversion -> identity evidence -> human review);
sanitized allowlisted raw-evidence snapshots with SHA-256 fingerprints
(8KB bound, never headers/tokens); append-only provider_events
diagnostics with an honest health panel; deterministic Source
disagreement explanations when credible sources conflict; a clearly
marked DEVELOPMENT-ONLY synthetic fixture playback exercising the real
pipeline (labeled onebuild-synthetic, hidden in production).
Unconfigured providers refuse with a recorded not_configured event and
zero requests; the 1build field vocabulary lives in ONE map
(webapp/services/provider_ingest.py) marked INFERRED for onboarding
correction; readiness spec
docs/superpowers/specs/2026-09-03-1build-provider-readiness.md;
onboarding runbook docs/owner/1build-onboarding.md; controlled sample
plan docs/owner/material-provider-validation-sample.md. 14 tests in
tests/test_provider_ingest.py.

## 5. Acceptance status

**OWNER VERIFIED (real world):** Resend account + manors.ai sending
domain; local SMTP credential; test email physically in Gmail; real
signup verification physically in Gmail; real END_USER activated and
logged in; live /healthz smtp check; owner admin credentials.
**OWNER PENDING:** Account/Delete manual acceptance (disposable test
account; docs/owner/customer-account-area.md); real-mailbox Forgot
password and resend checks (docs/owner/email-setup.md steps 6-7);
database/admin training continuation (Resume Here block in
database-training.md; paused at the Lesson 2 teach-back); headed owner
tour (17 sections); full checklist docs/owner/v1-owner-acceptance.md
(21 steps); hardware (docs/owner/hardware-acceptance-checklists.md,
OWNER DEVICE REQUIRED); production hosting/HTTPS/SMTP/BASE_URL
(activation checklist in production-deployment.md, OWNER CREDENTIAL
REQUIRED); Lowe's onboarding and 1build decisions (runbook + sample plan
ready); final human V1 acceptance; merge
authorization.

## 6. Deferred post-V1 (documented, not started)

Customer portal B/C items (docs/owner/customer-portal-gap-analysis.md:
job timeline, next visit, admin email notification for customer
messages, in-app password change, export, documents); data backlog
(docs/superpowers/specs/2026-09-02-post-v1-data-backlog.md: ZIP-CBSA,
productivity tuning from actuals, live pricing decision, Tableau).

## 7. Next single action

Owner return package: **docs/owner/owner-return-next-actions.md**.
First action: manually accept the Account/Delete flow with a
disposable test account (start the app, check /healthz shows smtp,
follow customer-account-area.md). Do not go further in one step.

## 8. Operating style

Brief "where we are" first; ONE next action; exact Claude Code prompt
when code work is needed; never make the owner reconstruct context;
one meaningful owner action at a time; always separate
software-complete from owner-verified; never merge or touch secrets
without explicit owner action.
