# v1 Automated Pre-Acceptance Evidence (2026-09-01)

Branch: feat/v1-completion-runway. Machine acceptance only; human
acceptance remains with the owner (docs/owner/v1-owner-acceptance.md).

## What ran

1. Full pytest suite: **306 passed, 2 deselected** (the two deselected
   tests require live network and are excluded by design), 48.7s.
2. Assembly pack validation: **13 assemblies valid**
   (`python -m cli.validate_packs`).
3. Owner tour self-check: all 15 sections headless inside the suite
   (tests/test_owner_tour.py).
4. Full Playwright pre-acceptance, part 1 (scripts/v1_acceptance.py
   against a fresh migrated database): **30/30 PASS**.
5. Server killed and restarted against the same database, part 2
   restart-persistence: **8/8 PASS**.
6. Em dash (U+2014) scan across the repo: **0 files**.

## Part 1 coverage (30 checks)

- Invite link generated; customer verified and activated; consumed
  invite replay rejected.
- Measurements to engine-priced estimate; lineage; explicit Reprice
  with sealed prior revision; proposal.
- Crew block scheduled; double-booking conflict NAMED (warn, not
  block); block start/complete records actual timestamps while the plan
  stays intact; labor actual recorded and compared against estimate.
- Device credential created via admin UI with the secret shown exactly
  once; device-capture/v1 contract ingestion; idempotent replay;
  invalid credential 401; revoked credential 401; device measurement
  lands unverified.
- Supplier CSV import via UI; analytics honest with real data.
- Security matrix as the customer: proposal shows zero internal
  economics; all internal surfaces denied; all write endpoints denied;
  another job's URL 404; missing CSRF rejected; open redirect
  neutralized.
- Layout: zero horizontal overflow across 18 surfaces x 5 viewports
  (360x800, 390x844, 768x1024, 1280x800, 1440x900); all form controls
  labeled; keyboard focus visible.
- Counters: zero unexpected console errors, zero 5xx responses, zero
  failed static assets across the whole run.

## Part 2 coverage (8 checks after a full process restart)

Customer account, job assignment, admin session data, schedule block
with actual timestamps, labor actuals, revoked device credential state,
imported price book row, and migration currency all survive a server
restart against the same database file.

## Reproducing

Seed a fresh database with an admin, start the app on port 5004, then
`python scripts/v1_acceptance.py`. The script prints one PASS/FAIL line
per check and exits nonzero on any failure.
