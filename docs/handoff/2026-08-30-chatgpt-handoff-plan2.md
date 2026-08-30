# BuilderSim — Handoff Brief #2: Plan 2 (Persistence + Web Surface)

**Date:** 2026-08-30
**For:** ChatGPT (or any assistant picking this up cold)
**Repo:** `C:\Users\Admin\Projects\buildersim`
**Branch:** `master` — clean, in sync with `origin/master`
**Owner:** Khaylub Thompson-Calvin
**Prior brief:** `docs/handoff/2026-08-09-chatgpt-handoff.md` — read it for full
architecture, key concepts, and the BLS datatype trap. This brief covers only
what changed and what comes next.

---

## 1. Where we are now

Sub-project 1 (the estimator engine core) is **done and merged**. Since the
2026-08-09 brief:

- `feat/estimator-engine-core` was **merged to `master`** (commit `a4b4b89`)
  and pushed. The prior brief's open item #4 ("branch not merged, awaiting
  integration decision") is resolved.
- State at merge: 84 offline tests + 2 network-marked BLS tests passing, 13
  trade packs validating, CLI producing honest bids (a bid against the all-seed
  price book totals $0.00 at 0% data quality with every line named as a gap —
  that is the system working).
- Acceptance criteria 1–5, 9, 10 of the spec are met. **Criteria 6, 7, 8 are
  Plan 2's gate** (see §3).

Nothing else in the repo has changed since the merge. Plan 2 has **not been
written** — that is the next building sequence.

## 2. The one rule (unchanged, non-negotiable)

**Never invent a number.** Unsourced values are excluded from arithmetic and
reported as named gaps, never estimated, averaged, or zero-filled. The
enforcement test is
`tests/test_rollup.py::test_seed_line_does_not_change_the_total`. Every design
decision in Plan 2 must preserve this — including in the database schema and
every template.

## 3. The next building sequence: Plan 2

Plan 2 is persistence and the web surface. Its gate is spec §12 acceptance
criteria:

> 6. Reopening a bid reproduces its original total exactly, after both the
>    price book and the packs have changed.
> 7. "Reprice" produces a new revision with a visible price delta.
> 8. A client proposal contains no cost, burden, overhead, or margin figure.

Scope as sketched in the spec and the 08-09 brief §9:

- **SQLAlchemy 2.0 + SQLite** in `instance/`. Jobs, work items, lines, price
  book, price cache, revisions, actuals, settings live in the DB. Assemblies
  stay as YAML files on disk, referenced by `assembly_id` + `pack_hash` (the
  hash is already stored on work items precisely for criterion 6).
- **Bid reproducibility** — snapshot the resolved `PriceRef`s at bid time so a
  reopened bid reprices at its original numbers even after the price book and
  packs move.
- **Reprice is an explicit action** creating a new revision with a visible
  price delta — never an automatic side effect of opening a job.
- **Flask + Jinja + HTMX.** Routes: dashboard, jobs CRUD, bid editor,
  `/lineage`, `/proposal`, `/steps`, `/price-book`, `/settings`.
- **Client proposal must not leak cost** — separate *serializers*, not just
  separate templates, plus a test asserting the proposal output contains no
  cost, burden, overhead, or margin key (criterion 8).
- **Timestamped DB backup before any import/migration** (the Summit pattern).
- Fold in prior open item #1: replace the single 90-day staleness window with a
  **per-source staleness window** (OEWS publishes annually, so 90 days flags
  every BLS wage as stale forever). This is a spec change — back-port it into
  the spec in the same commit, as was done twice in sub-project 1.

**Hard architectural rule carried forward:** no module under `engine/` may
import Flask or SQLAlchemy (`tests/test_architecture.py`). Plan 2 adds a thin
delivery/persistence layer *around* the engine; the engine itself must remain
priceable from a REPL with no server and no database.

### Expected sequence of work

1. Brainstorm + design spec for Plan 2 →
   `docs/superpowers/specs/` (dated, same style as the sub-project-1 spec).
2. Implementation plan with TDD tasks → `docs/superpowers/plans/`.
3. Execute task-by-task: failing test first, confirm the failure mode,
   implement, one conventional commit per task explaining *why*.

## 4. Open items inherited from sub-project 1

| # | Item | Disposition |
|---|---|---|
| 1 | Single 90-day staleness window vs annual OEWS data | **Fold into Plan 2** as a per-source window (spec change) |
| 2 | `data/zip_cbsa.csv` has ~80 starter rows; full crosswalk is published by HUD | Open; unlisted ZIPs fall through to manual metro selection by design |
| 3 | ~15 productivity rates shipped as `confirmed` by explicit owner decision | Needs tuning against real crew actuals (actuals arrive with sub-project 2) |
| 5 | 1build provider is a stub behind the existing interface | Deferred to sub-project 5; it is the only path to true SKU-level live material pricing |

## 5. Governance flag — still standing

The owner's vault still states, in two places, that the manors.ai **product
build is frozen until after graduation** (`02 Areas/Ventures/Manors.ai.md`;
`01 Projects/manors.ai/Product Architecture.md`). The vault checkpoint
(`01 Projects/manors.ai/ai-docs/2026-08-09 — BuilderSim Estimator Core
Checkpoint.md`) flags that sub-project 1 moved against this constraint at the
owner's direct request, and that formally lifting or reaffirming the freeze is
a Weekly Review decision that **has not yet been recorded**.

Practical reading: work on BuilderSim proceeds only when the owner directly
asks for it, session by session. Do not treat the freeze as lifted, and do not
expand scope on the assumption that it is. Current stated priorities are
CIS277A Data Analytics (A target, weekly Sunday deadlines) and the MTH65 prep
lane.

## 6. How to verify current state before building

```bash
cd C:\Users\Admin\Projects\buildersim
.venv/Scripts/python -m pytest                    # expect 84 passed
.venv/Scripts/python -m cli.validate_packs        # expect all 13 packs OK
.venv/Scripts/python -m cli.estimate examples/job_kitchen.json \
    --book tests/fixtures/golden_price_book.csv   # honest offline bid
```

If any of that fails, stop and report it before writing Plan 2 — do not build
on an unverified base.

## 7. Working conventions (unchanged)

- TDD, one conventional commit per task, *why* over *what*.
- Spec and plan in `docs/superpowers/` are the source of truth; fix the spec in
  the same commit when it turns out wrong.
- `Decimal` everywhere, `to_cents()` (ROUND_HALF_UP) for money, whitelist AST
  evaluator for formulas — never `eval()`, never `float`, never bare
  `.quantize()`.
- No new dependencies without a reason that survives being questioned.
- The owner values honest reporting over reassurance.
