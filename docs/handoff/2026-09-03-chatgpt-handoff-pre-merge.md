# Manors.ai Handoff: Pre-Merge State (2026-09-03)

> SUPERSEDED as the current handoff by
> [2026-09-06-chatgpt-handoff-current.md](2026-09-06-chatgpt-handoff-current.md)
> and the [master completion map](2026-09-06-buildersim-master-completion-map.md)
> (which add both native measurement tracks). This document remains
> the definitive frozen-V1-scope record.

SUPERSEDES [2026-09-02-chatgpt-handoff-current.md](2026-09-02-chatgpt-handoff-current.md).
A fresh session resumes from THIS document alone.

## 1. What BuilderSim is

Construction estimating and operations for a solo contractor under
Manors.ai: customer/job capture, measurements behind a human
confirm/correct trust gate, engine-priced estimates with full source
lineage, sealed immutable bid revisions with explicit-only Reprice,
client-safe proposals, scheduling/crews with honest planned-vs-actual
separation, two-way customer messaging, actuals and honest analytics,
price book with append-only history, supplier CSV, and a Price
Intelligence foundation with a provider validation harness. Flask 3 +
Jinja + HTMX, SQLAlchemy 2, Alembic/SQLite, Argon2id, Playwright.

## 2. Trust rules (non-negotiable, test-enforced)

Never invent a number; unknowns are named gaps, never zeros.
Decimal-as-TEXT money. Engine purity; no eval. Sealed revisions
immutable; Reprice explicit-only. Proposal allowlist serializer.
Unverified measurements never reach the engine. Admin/END_USER walls;
public signup creates end_user only; email verification required.
Price Intelligence: observations never change the book; only explicit
human Accept does; landed-cost claims need quantity plus known
delivery/fees for every candidate; matching suggests, the human link
decides; external providers refuse without credentials. Secrets never
in chat/Git/DB/pages. No U+2014 characters.

## 3. Exact repository state (verified 2026-09-03)

Repo `C:\Users\Admin\Projects\buildersim`
(KhaylubThompsonCalvin/buildersim). Branch
**feat/v1-completion-runway**, NOT merged; merge is an owner-only
decision. Migration current = head = `10deb2c5bab1`; **22 tables**.
**427 pytest passed, 0 failures** (2 network deselected by design); 13
assemblies; browser acceptance v1 **35/35** with a 22-surface x
5-viewport sweep, signup/account/messaging 60/60, auth 75/75; owner
tour **17/17** headless (section 7 covers Price Intelligence + the
validation harness). Evidence:
docs/acceptance/2026-09-03-v1-pre-merge-evidence.md.

## 4. V1 scope (FROZEN)

IN: everything in section 1 plus auth/signup/recovery, customer
Account/Delete (deactivate + anonymize), production-readiness software
(waitress, fail-safe boot, /healthz with provider visibility), device
SERVER contract (credentials, ingestion API, fixtures), admin action
dashboard, plain-language contextual help, material identity metadata,
cautious matching, Why-this-price and disagreement explainers, raw
provider evidence with fingerprints, provider health/events, the
validation harness, 1build onboarding runbook, and the controlled
material sample plan.
OUT (post-V1 / owner-gated): live 1build/Lowe's connections, physical
capture hardware (server contract is V1-sufficient by policy),
production deployment, verified unit conversions, portal enrichments
(timeline, next visit, documents, export, in-app password change),
admin notification email for customer messages, ZIP-CBSA completion,
productivity tuning, Tableau.

## 5. Acceptance status

OWNER VERIFIED (real world, unchanged): Resend account + manors.ai
sending domain, local SMTP credential, test email and a real signup
verification physically received in Gmail, real END_USER activated and
logged in, live /healthz smtp check, owner admin credentials.
OWNER PENDING (the entire remaining path, consolidated in ONE
document: **docs/owner/final-v1-owner-acceptance.md**, nine parts):
health check; admin walkthrough; customer walkthrough incl.
Account/Delete (destructive step waivable only by the owner's explicit
word); real-inbox Forgot-password and resend checks; training Lesson 2
teach-back; headed 17-section tour; then the Part 9 declarations:
"I ACCEPT V1" and the merge call. Hardware and production credentials
gate LAUNCH, not the merge.

## 6. Owner-return entry point

docs/owner/owner-return-next-actions.md (first screen: where we are,
priority order). The Visual Experience Layer (Higgsfield story system)
is a separate vault-tracked creative track (VE-1 production bible
complete; 1,000 credits expire 2026-09-17; application integration
gated behind this merge decision).

## 7. Next single action

Owner runs Part 1 of final-v1-owner-acceptance.md (the 2-minute health
check), then proceeds part by part. No session may merge, deploy, send
real mail, use real provider keys, or declare acceptance on the
owner's behalf.

## 8. Operating style

Brief "where we are"; ONE next action; exact commands; separate
software-complete from owner-verified; never reconstruct-from-scratch;
never touch secrets; merge only on the owner's explicit word.
