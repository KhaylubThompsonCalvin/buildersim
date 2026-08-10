# BuilderSim — Handoff Brief

**Date:** 2026-08-09
**For:** ChatGPT (or any assistant picking this up cold)
**Repo:** `C:\Users\Admin\Projects\buildersim`
**Branch:** `feat/estimator-engine-core` — 15 commits, **not yet merged to `master`**
**Owner:** Khaylub Thompson-Calvin

---

## 1. What this is

A construction estimating engine for a solo or small contractor. It turns
measurements into a defensible bid: materials, burdened labor, overhead,
margin, price — where **every number is traceable to a source with a date and
a confidence level**.

It is sub-project 1 of a larger program. Later sub-projects: job scheduler and
crew management, analytics, an expanded field-instruction runner, and a 1build
integration.

This is the software behind the **manors.ai** venture — a domain whose stated
concept is "improving home services and skilled trades through technology that
disappears into the background: scheduling, estimates, communication between
homeowners and tradespeople." See §8 for a governance flag about that.

## 2. The one rule that explains every design decision

**Never invent a number.**

A value that cannot be sourced is not estimated, averaged, defaulted, or
zero-filled. It is excluded from arithmetic and reported as a named gap. This
is inherited from the owner's existing `Project_Summit_40_Dashboard` system,
where the same rule is enforced in code via a `PLACEHOLDER_BILLS` exclusion set.

Concretely:

- A missing price does **not** become `0`. It becomes `extended=None`, is
  skipped by the summation, and appears in the gap report.
- Blank overhead settings do **not** get an industry average. The roll-up halts
  at `direct_cost` and the bid renders **"COST ONLY — not a price."**
- There is an executable test for this: a bid containing an excluded line must
  total *identically* to the same bid with that line deleted.
  `tests/test_rollup.py::test_seed_line_does_not_change_the_total`

If you change anything, do not break that test. It is the trust model.

## 3. Architecture

```
buildersim/
├─ engine/                  PURE DOMAIN — imports no Flask, no SQLAlchemy
│  ├─ expr.py               whitelist AST evaluator (never eval())
│  ├─ money.py              to_cents() — ROUND_HALF_UP, single source of truth
│  ├─ models/
│  │  ├─ price.py           PriceRef, BurdenStack, PriceContext
│  │  ├─ assembly.py        Assembly, InputSpec, MaterialSpec, LaborSpec
│  │  ├─ job.py             Job, WorkItem, MaterialLine, LaborLine, JobSettings
│  │  └─ rollup.py          Rollup, Gap, GapReport
│  ├─ packs.py              YAML -> Assembly, validates formulas, content hash
│  ├─ takeoff.py            inputs x assembly -> quantities (waste, rounding)
│  ├─ pricing.py            quantities x providers -> MaterialLine[]
│  ├─ labor.py              wage x burden x hours -> LaborLine[]
│  ├─ rollup.py             direct -> OH -> contingency -> price -> tax
│  ├─ quality.py            gaps, staleness, degraded, quality score
│  ├─ assemble.py           composition root: spec dict -> priced Job
│  └─ providers/            base, local_book, bls_labor, bls_ppi, onebuild
├─ data/
│  ├─ assemblies/           13 trade packs (framing, drywall, concrete, generic)
│  ├─ price_book.template.csv    all rows ship as `seed`
│  └─ zip_cbsa.csv          ZIP -> CBSA crosswalk (PARTIAL — see §7)
├─ cli/                     validate_packs.py, estimate.py
├─ tests/                   84 offline + 2 network-marked
└─ docs/superpowers/
   ├─ specs/2026-08-09-builder-estimator-core-design.md
   └─ plans/2026-08-09-estimator-engine-core.md
```

**Hard rule, enforced by a test:** no module under `engine/` may import `flask`,
`sqlalchemy`, or `webapp`. See `tests/test_architecture.py`. A complete job must
be priceable from a REPL with no server and no database.

## 4. Key concepts you need before touching the code

### PriceRef — the traceability atom

Every monetary value carries one:

```python
PriceRef(value, unit, source, as_of, confidence, rule)
```

`confidence` is one of `confirmed | escalated | seed | unresolved`. Only the
first two participate in arithmetic — `INCLUDED_CONFIDENCES` in
`engine/models/price.py` is the single enforcement point.

**Staleness is orthogonal to confidence.** A `confirmed` price older than the
window is still included in the math; it only lowers the quality score.

### Assemblies are data, not code

A trade assembly is a YAML file declaring inputs, material formulas, labor
productivity, and field steps. One file feeds the takeoff, the material cost,
the labor hours, **and** the step-by-step instructions.

```yaml
materials:
  - {sku: 2X4-STUD, qty: "ceil(length_ft * 12 / spacing_in) + 1", waste_pct: 10, rounding: up}
labor:
  - {trade: carpenter, soc: "47-2031", productivity_hr_per: 0.045, quantity: "length_ft * height_ft"}
```

Formulas run through a **whitelist AST evaluator** (`engine/expr.py`). Permitted
names are that assembly's declared inputs plus `ceil floor round min max abs
sqrt`. Everything else raises at pack-load time. `eval()` is never used — do not
"simplify" this.

`rounding` (`up | none | quarter`, default `up`) is applied **after** waste. You
cannot buy 0.6 of a stud. Concrete uses `quarter` because that is how ready-mix
is ordered.

### The economics (this is where contractors go broke)

```
direct_cost   = materials + burdened_labor
overhead      = total_labor_hours x overhead_rate_per_hour
contingency   = (direct_cost + overhead) x contingency_pct
break_even    = direct_cost + overhead + contingency
PRICE         = break_even / (1 - target_margin_pct)      <- DIVISION
tax           = taxable_basis x rate
```

Three things that are deliberate and must not be "fixed":

1. **Overhead is recovered per labor hour, not as a percent of cost.** A $5,000
   fixture consumes no truck, phone, or insurance — it sits on a pallet.
   Overhead scales with time on the job. `pct_of_direct` exists as a configured
   alternative for GCs who require that structure.
2. **Price is computed by division from margin, never markup multiplication.**
   A 20% markup is a 16.7% margin. The UI shows both permanently and adjacently.
3. **Workers' comp is rated per trade**, keyed by SOC code on the labor line —
   not a company-wide figure. Framing carries a far higher rate than drywall
   finishing, and a global rate misprices both.

`target_margin_pct` is bounded `0 <= m < 0.95` because the division diverges.

### Money rounding

All money goes through `engine/money.py::to_cents()` which uses
**ROUND_HALF_UP**. Python's `Decimal.quantize` defaults to banker's rounding,
which turned `16.95 x 1.10` into `18.64` instead of `18.65`. The trades round
half up. Never call `.quantize()` on money directly — call `to_cents()`.

`Decimal` everywhere. Never `float`.

## 5. How to run it

```bash
cd C:\Users\Admin\Projects\buildersim
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"

.venv/Scripts/python -m pytest                    # 84 tests, no network
.venv/Scripts/python -m pytest -m network         # 2 live BLS tests

.venv/Scripts/python -m cli.validate_packs        # validates all 13 packs

# Offline bid (labor unresolved, honestly reported):
.venv/Scripts/python -m cli.estimate examples/job_kitchen.json \
    --book tests/fixtures/golden_price_book.csv

# With live BLS wages:
.venv/Scripts/python -m cli.estimate examples/job_kitchen.json \
    --book tests/fixtures/golden_price_book.csv --bls
```

Running against the shipped `data/price_book.template.csv` (all seed rows)
correctly produces `MATERIALS 0.00`, `DATA QUALITY 0%`, and names all 11 lines
as gaps. That is the system working, not a bug.

## 6. BLS integration — read this before touching it

Wages come from the free BLS Public Data API v2. Series IDs are **constructed,
not searched**:

```
OE U M <7-digit area> 000000 <6-digit SOC, no hyphen> <2-digit datatype>
```

**The datatype code is a trap.** Verified live for SOC 47-2031 in area 0038900:

| code | value | meaning |
|---|---|---|
| 01 | 9210 | employment |
| **03** | **37.47** | **mean hourly wage — use this** |
| 04 | 77940 | mean annual (= 03 x 2080) |
| 08 | 35.44 | hourly median |
| 13 | 73710 | annual median (= 08 x 2080) |

Using `13` returns an annual salary where an hourly rate is expected and
inflates labor cost by ~2000x. The failure is **silent** — the value parses,
confidence reads `confirmed`, the lineage looks correct. Only a plausibility
bound catches it. That bound is
`tests/test_bls_labor.py::test_wage_is_an_hourly_rate_not_an_annual_salary`.

The `fetch` callable is injected so the default suite never hits the network.
`http_fetch` is the only function that makes a request.

## 7. Known open items

| # | Item | Status |
|---|---|---|
| 1 | **Staleness window vs annual data.** OEWS publishes annually (current data 2025-05), so a 90-day window flags every BLS wage as stale forever. Correct fix is a per-source window rather than one job-level number. Left undone deliberately — it is a spec change. | Open, for Plan 2 |
| 2 | **`data/zip_cbsa.csv` is partial** — ~80 starter rows. The full ZIP-CBSA crosswalk is published by HUD. Unlisted ZIPs resolve to `None`, the chain falls through, and the user selects a metro manually (spec §10). | Open |
| 3 | **Productivity rates are judgment calls.** ~15 `productivity_hr_per` values across the packs are typical published residential figures, marked with a comment noting the basis. The owner explicitly chose to ship them as confirmed rather than seed. They should be tuned against real crew actuals. | Decided, needs tuning |
| 4 | **Branch not merged.** `feat/estimator-engine-core` is 15 commits ahead of `master`, working tree clean, awaiting the owner's integration decision. | Awaiting owner |
| 5 | **1build provider is a stub.** Returns `None` until an API key is set; interface is in place. 1build is the only source giving true SKU-level live pricing by county. | Deferred to sub-project 5 |

## 8. Governance flag — read before proposing next steps

The owner's knowledge vault states, in two places, that the manors.ai
**product build is frozen until after graduation**:

- `02 Areas/Ventures/Manors.ai.md` — "Product build frozen until after graduation."
- `01 Projects/manors.ai/Product Architecture.md` — "Out of scope (v1): The
  coordination platform (frozen)."

BuilderSim is that coordination platform's estimating half. Building it moves
against a stated constraint the owner set for himself. That may be a deliberate
change of mind — it is his call — but **do not treat the freeze as lifted
without him saying so**, and do not quietly expand scope on the assumption that
it is.

Current academic context from the vault: CIS277A Data Analytics (A target,
weekly Sunday deadlines) and MTH65 prep are the stated priorities.

## 9. What is next (Plan 2, not yet written)

Persistence and the web surface:

- SQLAlchemy 2.0 + SQLite in `instance/`. Jobs, work items, lines, price book,
  price cache, revisions, actuals, settings in the DB. Assemblies stay as YAML
  files on disk, referenced by `assembly_id` + `pack_hash`.
- **Bid reproducibility** — reopening a bid must reprice at its original
  numbers after both the price book *and* the packs have changed. This is why
  work items already store `pack_hash`.
- **Reprice as an explicit action** creating a new revision with a visible
  price delta.
- Flask + Jinja + HTMX. Routes: dashboard, jobs CRUD, bid editor, `/lineage`,
  `/proposal`, `/steps`, `/price-book`, `/settings`.
- **Client proposal must not leak cost.** Separate serializers, not just
  separate templates, plus a test asserting the proposal output contains no
  cost, burden, overhead, or margin key.

Acceptance criteria 6, 7, and 8 in the spec are Plan 2's gate.

## 10. Working conventions

- TDD: write the failing test, run it, confirm the failure mode, then implement.
- One commit per task, conventional-commit style, explaining *why* not just what.
- The spec and plan in `docs/superpowers/` are the source of truth. If you
  discover the spec is wrong, **fix the spec in the same commit** — two such
  back-ports already happened (material rounding, margin ceiling).
- Do not add dependencies without a reason that survives being questioned.
- The owner values honest reporting over reassurance. If something is broken,
  say so plainly with the output.
