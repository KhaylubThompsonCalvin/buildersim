# Manors.ai Handoff: v1 Completion Runway (2026-09-01)

> SUPERSEDED for current status by
> [2026-09-01-chatgpt-handoff-v1-owner-acceptance.md](2026-09-01-chatgpt-handoff-v1-owner-acceptance.md)
> (adds account recovery, real transactional email with owner-verified
> delivery, the customer Account/Delete area, and the provider
> incident safeguards; HEAD and test counts here are historical).

This handoff SUPERSEDES
[2026-09-01-chatgpt-handoff-current-state.md](2026-09-01-chatgpt-handoff-current-state.md),
which remains the best plain-language guide to the database and the
product foundations. Read that one for background; read this one for
where v1 actually stands today.

## Where the code is

- Repo: `C:\Users\Admin\Projects\buildersim`
  (GitHub: KhaylubThompsonCalvin/buildersim)
- Base of this work: master at `15cbbb84a510d77eea5433dbc24e1679a2c712bf`
- All new work is on branch **`feat/v1-completion-runway`** and is
  intentionally NOT merged. Merging is an owner action.
- Migration head: `7f049272cc40` (crew/schedule), chain
  12bbbb9ae1e8 -> 7885ee71a27c -> 307a14b6232d -> ae6d4db78446 ->
  7f049272cc40. **20 tables total**: 19 domain tables plus the
  alembic_version bookkeeping table.
- Verification state: **323 pytest passed, 2 deselected (network)**,
  13 assemblies valid, owner tour 16/16 sections self-checked in the
  suite, full Playwright pre-acceptance 30/30 plus 8/8 restart
  persistence (docs/acceptance/2026-09-01-v1-pre-acceptance.md) plus
  the 44-check self-signup acceptance (scripts/signup_acceptance.py),
  U+2014 count 0.

## Phase status (completion labels)

| Phase | Status |
| --- | --- |
| Owner Database + Admin Training package | READY FOR OWNER (must never be marked COMPLETE while the owner is absent) |
| Guided Owner Tour (scripts/owner_tour.py, 16 sections, isolated DB) | READY FOR OWNER |
| Self-service end-user signup (Create account, email verification, server-fixed role) | COMPLETE |
| Device authentication design + implementation | COMPLETE |
| Device client API (/api/device/v1, bearer bsd_ tokens, scope measurements:ingest) | COMPLETE |
| Versioned native capture contract (device-capture/v1 + 4 fixtures) | COMPLETE |
| Native capture hardware (RoomPlan, ARCore, laser, RGB depth) | OWNER DEVICE REQUIRED |
| Material price intelligence research | COMPLETE (1build trial itself: OWNER DECISION REQUIRED) |
| Supplier CSV price import (UI + service, 500-row cap, per-row errors) | COMPLETE |
| Scheduling + crew workflow (crews, week view, named conflicts, honest actuals) | COMPLETE |
| Production deployment readiness (waitress, /healthz, fail-safe boot, runbook) | COMPLETE software-side; going live: OWNER CREDENTIAL REQUIRED |
| Full automated v1 pre-acceptance | COMPLETE |
| v1 owner acceptance package (docs/owner/v1-owner-acceptance.md) | READY FOR OWNER |
| Final Human v1 Acceptance | OWNER ONLY, not marked complete |

## What the owner runs on return

- Start: `.venv\Scripts\python -m flask --app webapp run`
- Owner tour: `.venv\Scripts\python scripts\owner_tour.py --pause`
- Tests: `.venv\Scripts\python -m pytest` (expect 323 passed)
- Full acceptance replay: seed a fresh DB + admin, serve on port 5004,
  `.venv\Scripts\python scripts\v1_acceptance.py`
- Database: `flask --app webapp db-status | db-backup | db-upgrade`;
  browse at /admin/database; SQL recipes in docs/database/runbook.md
- Production (when credentialed): `flask --app webapp serve` behind
  HTTPS per docs/owner/production-deployment.md; monitor /healthz

## File map (new since the superseded handoff)

- `docs/owner/` : database-training.md, admin-training.md,
  owner-acceptance-tour.md, owner-tour-test-map.md,
  production-deployment.md, **v1-owner-acceptance.md** (start here)
- `scripts/owner_tour.py`, `scripts/v1_acceptance.py`,
  `scripts/signup_acceptance.py`
- Self-signup: routes in `webapp/routes/auth.py` (/auth/signup,
  /auth/verify), service in `webapp/services/users.py` (self_register),
  templates auth/signup*.html + verified.html, tests/test_signup.py,
  security review in
  `docs/superpowers/specs/2026-09-01-self-signup-security.md`
- `docs/api/device-capture-contract-v1.md` +
  `tests/fixtures/device_contract/` (roomplan, arcore, laser, rgb_depth)
- `docs/superpowers/specs/` : 2026-09-01-device-authentication-design,
  2026-09-01-material-price-intelligence,
  2026-09-01-scheduling-crew-design, hardware addendum in
  2026-09-01-measurement-hardware-research
- `webapp/` : models (DeviceCredential, CrewMember, ScheduleBlock,
  ScheduleAssignment), services/devices.py, services/scheduling.py,
  pricebook import_csv, routes/device_api.py, routes/schedule.py,
  cli_admin serve + email-status, /healthz
- `docs/acceptance/2026-09-01-v1-pre-acceptance.md` : evidence
- `docs/database/schema.md` + runbook.md : regenerated for 20 tables

## Remaining v1 blockers (all owner-gated, none software)

1. Owner completes training + tour + acceptance checklist
   (docs/owner/v1-owner-acceptance.md). Human acceptance is the owner's
   to declare; nothing autonomous may declare it.
2. OWNER DEVICE REQUIRED: native capture clients need real hardware
   and signing toolchains. The server side is live and tested.
3. OWNER CREDENTIAL REQUIRED: host, domain, HTTPS, SMTP account for
   going live and sending real mail.
4. OWNER DECISION REQUIRED: whether to trial 1build for live material
   pricing; hosting/backup-offsite choices.
5. Owner decides whether and when to merge feat/v1-completion-runway
   to master.

## Standing trust rules (unchanged, enforced by tests)

Never invent a number (unknown is never zero); unverified measurements
never feed the engine; sealed revisions are immutable; Reprice is
explicit-only; proposals expose zero internal economics; secrets are
stored only as Argon2id hashes or SHA-256 digests; no U+2014 in
owner-controlled text.
