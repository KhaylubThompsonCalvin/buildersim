# BuilderSim — Handoff Brief #3: Frontend Phase Complete

**Date:** 2026-08-30
**For:** ChatGPT (or any assistant/operator picking this up cold)
**Repo:** `C:\Users\Admin\Projects\buildersim`
**Branch:** `feat/frontend-experience` — clean tree, 2 commits ahead of local
`master`; local `master` is itself 2 doc commits ahead of `origin/master`
(nothing has been pushed)
**Owner:** Khaylub Thompson-Calvin
**Prior briefs:** `docs/handoff/2026-08-09-chatgpt-handoff.md` (engine
architecture, key concepts, BLS trap) · `docs/handoff/2026-08-30-chatgpt-handoff-plan2.md`
(persistence design gate). This brief supersedes neither — it adds the
frontend phase on top.

---

## 1. Where the program stands — phase map

| Phase | Status |
|---|---|
| Sub-project 1 / Plan 1 — estimator engine core + CLI | **COMPLETE**, merged to master (`a4b4b89`) |
| Plan 2 design spec — persistence + web surface | **WRITTEN** (`f2b8db2`), implementation NOT started |
| **Frontend experience (frontend-first resequencing)** | **BUILT AND VERIFIED** — this brief (`89cf973` spec, `cb72644` implementation) |
| Persistence implementation (SQLAlchemy/SQLite) | NOT started — next natural phase |
| Camera/LiDAR/vision measurement subsystem | NOT started — documented contract only |
| Scheduler · analytics · 1build | NOT started, out of scope |

**Sequencing decision of record:** the owner explicitly chose frontend-first
(experience before persistence). The frontend spec
(`docs/superpowers/specs/2026-08-30-frontend-experience-design.md`) records
this without rewriting the Plan 2 persistence spec, which remains the design
of record for the backend.

## 2. Confirmed test evidence — end to end

Verified on 2026-08-30, on `feat/frontend-experience`, offline:

```
.venv/Scripts/python -m pytest            →  123 passed, 2 deselected
.venv/Scripts/python -m cli.validate_packs →  OK: 13 assemblies validated
```

- **84 engine tests** — untouched from Plan 1, still green, including the
  trust-model test `tests/test_rollup.py::test_seed_line_does_not_change_the_total`
  and the purity guard `tests/test_architecture.py` (engine imports no
  Flask/SQLAlchemy/webapp — the frontend added none).
- **39 new webapp tests** (`tests/test_webapp.py`), all green:
  - every route renders (13 pages), every page carries the demo ribbon,
    unknown jobs/states 404
  - all 8 scan-flow states render
  - demo numbers are engine output: the kitchen job prices, unresolved lines
    carry `extended=None` and are excluded, the cost-only job renders
    "COST ONLY", the two revisions show a real price delta
  - measurement trust: unverified measurements are unusable; `POST /measure/apply`
    refuses unconfirmed values; confirmed measurements build a real
    engine-priced work item (full New Job → Scan → Confirm → Estimate loop
    exercised in-test)
  - proposal safety, three layers: exact recursive key allowlist on the
    serializer, forbidden-substring scan (cost/burden/wage/rate/overhead/
    margin/markup/break_even/contingency/hours/confidence/source/direct/comp),
    and a rendered-page scan proving the internal dollar amounts and
    vocabulary are absent from the client sheet; cost-only proposals refused
- **Browser-verified** (Playwright, phone 390px and desktop 1280px):
  dashboard, estimate editor, full scan state machine with HTMX swaps
  (confirm click flips the badge live), proposal page. One trust violation
  was caught visually and fixed: a zero-sourced job displayed `$0.00`; it now
  shows "nothing sourced yet".

The 2 deselected tests are the live-network BLS tests, excluded by default by
design (`-m 'not network'`).

## 3. What the frontend is

Flask + Jinja + HTMX (vendored `webapp/static/vendor/htmx.min.js` — no CDN,
offline-capable), server-rendered, mobile-first with a bottom tab bar and a
desktop side rail. No SPA framework. Design system: "field ledger" — paper +
graphite ink + chalk-line blue, monospace for all provenance, safety orange
reserved exclusively for gaps/low confidence.

Surfaces: dashboard `/` · jobs `/jobs/` · new job `/jobs/new` · measure
`/jobs/<slug>/measure/` (14 capture UX states, simulated + labeled) ·
estimate editor `/jobs/<slug>` · lineage `/jobs/<slug>/lineage` (prices AND
measurements) · revisions `/jobs/<slug>/revisions` · client proposal
`/jobs/<slug>/proposal` · field steps `/jobs/<slug>/steps` · price book ·
settings.

**The demo adapter is the honesty mechanism** (`webapp/demo.py`): an
in-memory store that prices sample jobs through the REAL engine from labeled
fixture sources — the golden fixture price book, a June sample variant, and a
recorded real BLS wage response (carpenter 47-2031, Portland, $37.47/hr).
Anything unsourced (drywall SKUs, mason/drywall wages) stays `unresolved` and
renders as a named dashed gap. Nothing persists; every page carries
"Demo workspace — sample data throughout. Nothing is saved."

**MeasurementRef** (`webapp/viewmodels.py`) extends "never invent a number"
to physical dimensions: value · unit · source · method (manual | laser |
lidar_roomplan | arcore_depth | rgb_metric_depth | imported_plan) ·
captured_at · confidence · verification_status. Only confirmed/corrected
values can feed the engine. This is a frontend contract; the durable domain
model is designed later around it.

Unbuilt capabilities are visibly disabled and labeled "not built yet"
(Reprice, CSV import, settings editing) — nothing fake-functional.

## 4. Operator / admin runbook

```bash
cd C:\Users\Admin\Projects\buildersim

# environment (already installed; for a fresh machine):
python -m venv .venv
.venv/Scripts/pip install -e ".[dev,web]"     # web extra = flask==3.1.2

# verify (do this before and after any change):
.venv/Scripts/python -m pytest                 # expect 123 passed
.venv/Scripts/python -m cli.validate_packs     # expect 13 OK

# run the app:
.venv/Scripts/python -m flask --app webapp run
# → http://127.0.0.1:5000  — walk Dashboard → New Job → Measure → confirm
#   → Estimate → Lineage → Revisions → Proposal → Steps

# CLI path still works with no webapp/database:
.venv/Scripts/python -m cli.estimate examples/job_kitchen.json \
    --book tests/fixtures/golden_price_book.csv
```

Git administration:

- `feat/frontend-experience` is NOT merged. Merge to `master` when the owner
  approves the phase.
- Nothing is pushed: `origin/master` is at `a4b4b89`; local `master` adds
  `db136ae` (handoff #2) and `f2b8db2` (Plan 2 spec); this branch adds
  `89cf973` + `cb72644`. Push order when authorized: `master` first, then the
  branch (or merge then push).
- Commit style: conventional commits explaining *why*; the spec/plan files in
  `docs/superpowers/` are the source of truth — if one is wrong, fix it in
  the same commit.

## 5. Invariants any future session must not break

1. **Never invent a number.** Unsourced values are excluded from arithmetic
   and named as gaps — through the adapter, the templates, and (now) the
   measurement flow. The enforcement tests are named in §2.
2. **Engine purity.** Nothing under `engine/` imports Flask, SQLAlchemy, or
   webapp. `tests/test_architecture.py` is the law.
3. **Proposal boundary is a serializer, not CSS.** New client-visible fields
   require deliberately updating the allowlist test.
4. **Unverified measurements never reach the engine.** The confirm/correct
   gate is the measurement twin of the price exclusion rule.
5. **Reads never reprice.** Opening a revision shows its numbers; Reprice is
   an explicit action (currently a labeled, disabled control).

## 6. Governance — unchanged

The Manors.ai product freeze ("frozen until after graduation") has still not
been formally lifted in the owner's vault; work proceeds only on the owner's
explicit per-session authorization, which for the latest session covered
frontend work only. Do not expand into scheduling, analytics, 1build, camera
ML implementation, or persistence without the owner saying so. Current stated
academic priorities remain CIS277A (A target, weekly Sunday deadlines) and
the MTH65 prep lane.

## 7. Recommended next steps (in order, each needs owner authorization)

1. **Owner review of the frontend** — run the app, walk the flow, note UX
   changes wanted while it's cheap.
2. **Merge `feat/frontend-experience` to `master` and push** everything.
3. **Plan 2 implementation plan** (`docs/superpowers/plans/`) — TDD task
   decomposition from the persistence spec. Persistence replaces
   `webapp/demo.py::DemoStore` behind the existing templates/view models;
   start with the two declared engine touches (caller-supplied IDs,
   per-source staleness) since they cause fixture churn.
4. Later, separately: the measurement provider subsystem (RoomPlan/ARCore,
   RGB-depth research per the frontend spec §7), which plugs into the
   already-built scan states and MeasurementRef contract.

## 8. Known open items

- Settings and price book are read-only until persistence provides writes.
- Measure→assembly mapping currently builds one interior-wall work item from
  Wall A; generalizing it is a persistence-phase design task.
- Inherited engine items: partial ZIP→CBSA crosswalk (~80 rows), productivity
  rates pending real crew actuals, 1build stub (sub-project 5).
- The per-source staleness change is spec'd (Plan 2 §11) but not yet
  implemented in `engine/quality.py` — the demo honestly shows a BLS wage
  flagged STALE under the current 90-day window, which is the motivating bug.
