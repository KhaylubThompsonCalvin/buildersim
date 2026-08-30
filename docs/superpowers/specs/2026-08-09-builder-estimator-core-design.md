---
type: project
status: planning
tags: [buildersim, estimating, construction, python, flask]
created: 2026-08-09
updated: 2026-08-30
---

# BuilderSim — Estimator Core (Design Spec)

**Sub-project 1 of the BuilderSim program.** Scope of this spec is the Estimator
core only: measure → materials → labor → cost → price → profit, with full price
provenance. Scheduler, crew management, and analytics are named here as
downstream consumers and each get their own spec.

---

## 1. Purpose

Give a solo or small contractor a bid they can trust and defend.

Every number the tool prints must be traceable to a source with a date and a
confidence level. A number that cannot be sourced is not estimated, averaged, or
defaulted — it is excluded from the math and named as a gap. A bid built on an
invented overhead rate is worse than no bid, because it looks finished.

### Inherited patterns

This design deliberately inherits from two existing bodies of work.

**`Project_Summit_40_Dashboard` / `build_project_summit_dashboard.py`:**

- Metric catalog — every number registers its source, path, rule, refresh
  frequency, and confidence. Here this collapses into the `PriceRef` object
  that rides on every monetary value.
- Data lineage — a first-class view showing where each number came from.
- `PLACEHOLDER_BILLS` rule — seed and unresolved values are excluded from all
  math, never silently averaged in.
- Data quality score — computed from actual gaps, never asserted.
- `explain()` box — every visual states Question · Chart/View choice · How to
  read · Action. Ported as a Jinja macro.
- Timestamped backup before every write.

**`incident_training_engine`:**

- `engine/` holds pure domain logic and imports no web framework.
- `webapp/` is a thin Flask delivery layer.
- `data/` holds content as data packs, not code.
- `cli/` holds generators and maintenance commands.
- Python · Flask · pydantic · pytest.

### Non-goals for this spec

- Job scheduling, dispatch, calendars (sub-project 2).
- Crew rosters, timesheets, payroll (sub-project 2).
- Historical analytics and productivity feedback loops (sub-project 3). This
  spec stores the data those need; it does not read it.
- Invoicing, payments, accounting integration.
- Multi-user accounts, roles, or authentication. Single-operator, local.

---

## 2. Users and context

| | |
|---|---|
| Primary user | Solo or small contractor, 2–4 person crew |
| Estimating context | Desktop or laptop, often offline |
| Field context | Phone, viewing steps and logging actuals |
| Trades at launch | Framing/carpentry · Drywall & paint · Concrete/flatwork · Generic |
| Deployment | Local. `pip install`, `flask run`. No container, no cloud dependency |

Offline capability is a hard requirement, not a nice-to-have. The tool must
produce a complete, defensible bid with no network connection.

---

## 3. Architecture

```
buildersim/
├─ engine/                  PURE DOMAIN — imports no Flask, no SQLAlchemy
│  ├─ models/               pydantic v2 models
│  ├─ packs.py              load + validate YAML assemblies
│  ├─ expr.py               whitelist AST evaluator (no eval)
│  ├─ takeoff.py            inputs × assembly → quantities (+ waste)
│  ├─ pricing.py            quantities × providers → costed lines
│  ├─ labor.py              productivity × crew × burden → labor cost
│  ├─ rollup.py             direct → overhead → contingency → price → tax
│  ├─ quality.py            gaps, staleness, data-quality score
│  └─ providers/            PriceProvider adapters
│     ├─ base.py            the interface
│     ├─ bls_labor.py       BLS OEWS wages by metro          LIVE
│     ├─ bls_ppi.py         BLS PPI material escalation      LIVE
│     ├─ local_book.py      user price book                  LOCAL
│     └─ onebuild.py        1build GraphQL                   STUB
├─ data/
│  ├─ assemblies/           framing/ drywall/ concrete/ generic/
│  └─ price_book.template.csv
├─ webapp/                  Flask: config, models (ORM), routes, services,
│                           templates, static
├─ cli/                     estimate.py · sync_prices.py · validate_packs.py
├─ instance/                SQLite database (gitignored)
├─ tests/                   pytest
└─ docs/
```

### The dependency rule

`engine/` must never import from `webapp/`, and must never import SQLAlchemy.
A complete job must be priceable from a Python REPL or the CLI with no server
and no database. This is what makes the engine testable, and what lets the
future analytics phase run as a pandas script over the same objects rather than
becoming a second system.

Enforcement: a test asserts that no module under `engine/` imports `flask`,
`sqlalchemy`, or `webapp`.

### Data flow

```
Job
 └─ WorkItem (assembly_id + pack_hash, inputs{})
      ├─ takeoff.py   → quantities with waste applied
      ├─ pricing.py   → MaterialLine[] each carrying a PriceRef
      ├─ labor.py     → LaborLine[]   each carrying a PriceRef
      └─ rollup.py    → direct_cost
Job.rollup
      direct_cost → overhead → contingency → break_even → price → tax → total
quality.py reads the whole tree sideways → GapReport + data-quality score
```

---

## 4. Domain model

All monetary values use `Decimal`. Never `float`.

### PriceRef — the traceability atom

```python
class PriceRef(BaseModel):
    value: Decimal
    unit: str
    source: str        # "bls:oews:47-2031:CBSA-38900"
                       # "book:HomeDepot"
                       # "bls:ppi:WPU081:escalated-from:2026-03-14"
                       # "1build:county:41051"
    as_of: date
    confidence: Literal["confirmed", "escalated", "seed", "unresolved"]
    rule: str          # human-readable computation rule, for the lineage view
```

Confidence semantics — these are enforced in `rollup.py`, not by convention:

| Confidence | Meaning | Effect on math |
|---|---|---|
| `confirmed` | Directly sourced, within staleness window | Included |
| `escalated` | Book cost adjusted by a PPI index | Included, flagged in lineage |
| `seed` | Template placeholder shipped with the app | **Excluded**, listed as gap |
| `unresolved` | No provider returned a value | **Excluded**, listed as gap |

Staleness is orthogonal to confidence. A `confirmed` price older than its
staleness window is included in the math but flagged **STALE** and lowers the
data-quality score.

> **Revised 2026-08-30 (Plan 2).** The window is per source, not global: a
> mapping from `source`-string prefix to days (longest prefix wins, `"default"`
> fallback of 90). A single global window is incompatible with annual OEWS
> publication — it would flag every current BLS wage as stale forever. See the
> [Plan 2 spec](2026-08-30-persistence-web-surface-design.md) §11 for the
> design and window rationale.

### Core entities

```python
class Job(BaseModel):
    id: UUID
    name: str
    client: str | None
    site_zip: str                      # drives metro lookup + tax jurisdiction
    status: Literal["draft", "bid", "won", "lost", "complete"]
    created_at: datetime
    bid_date: date | None
    work_items: list[WorkItem]
    settings: JobSettings              # snapshot of settings at bid time
    revision: int

class WorkItem(BaseModel):
    id: UUID
    assembly_id: str                   # "framing.wall.interior"
    pack_hash: str                     # content hash of the pack at bid time
    name: str
    inputs: dict[str, float | str]
    waste_pct_override: Decimal | None
    material_lines: list[MaterialLine]
    labor_lines: list[LaborLine]
    valid: bool
    error: str | None                  # failing expression, if invalid

class MaterialLine(BaseModel):
    sku: str
    description: str
    qty: Decimal
    unit: str
    waste_pct: Decimal
    unit_cost: PriceRef
    extended: Decimal | None           # None when unit_cost is excluded

class LaborLine(BaseModel):
    trade: str
    soc_code: str                      # "47-2031"
    quantity: Decimal                  # the quantity productivity applies to
    productivity_hr_per: Decimal       # HOURS PER ONE UNIT of `quantity`
    hours: Decimal                     # = quantity × productivity_hr_per
    base_wage: PriceRef
    burden: BurdenStack
    burdened_rate: Decimal | None
    extended: Decimal | None           # None when base_wage is excluded

class BurdenStack(BaseModel):
    """Components are fractions of base wage, e.g. 0.0765 for FICA.
    workers_comp is keyed by SOC code, not global — see §5.1."""
    fica: PriceRef
    futa_suta: PriceRef
    workers_comp: PriceRef             # rated per trade
    general_liability: PriceRef
    benefits: PriceRef

    @property
    def multiplier(self) -> Decimal: ...   # 1 + sum(components)
```

`productivity_hr_per` is always **hours per one unit of `quantity`**, never its
inverse. An assembly whose natural figure is units-per-hour must express the
reciprocal in the pack.

### JobSettings — snapshotted onto the job at bid time

```python
class JobSettings(BaseModel):
    overhead_method: Literal["per_labor_hour", "pct_of_direct"]
    annual_overhead: Decimal | None            # user-supplied; no default
    annual_billable_hours: Decimal | None      # user-supplied; no default
    overhead_pct: Decimal | None               # only if pct_of_direct
    contingency_pct: Decimal
    target_margin_pct: Decimal
    material_tax_rate: Decimal
    labor_taxable: bool                        # state-dependent, configured
    # Revised 2026-08-30 (Plan 2): was `staleness_days: int = 90`.
    # Per-source windows, longest-prefix match on PriceRef.source:
    staleness_windows: dict[str, int] = {"default": 90, "bls:oews": 730, "bls:ppi": 90}
```

`annual_overhead` and `annual_billable_hours` have **no defaults and no
fallbacks.** See §5.4.

---

## 5. Economics

### 5.1 Burdened labor rate

Base wage comes live from `BlsLaborProvider` (BLS OEWS, keyed by SOC code and
the metro derived from `site_zip`). The burden stack is user-configured once and
applied per line:

```
burdened_rate = base_wage × (1 + fica + futa_suta + workers_comp
                               + general_liability + benefits)
```

Workers' compensation is **rated per trade**, not per company, and therefore
lives on the labor line keyed by the assembly's SOC code — not in a global
setting. Framing carries a materially higher comp rate than drywall finishing,
and a global rate would systematically misprice both.

Both `base_wage` and each burden component carry a `PriceRef`.

### 5.2 Overhead — recovered per labor hour

Default method:

```
overhead_rate_per_hour = annual_overhead ÷ annual_billable_hours
job_overhead           = total_labor_hours × overhead_rate_per_hour
```

**Rationale.** Percentage-of-cost recovery assigns overhead to materials. A
$5,000 fixture would absorb $750 of overhead under a 15% rule, but that fixture
consumes no truck time, no phone time, no insurance exposure, and no evening
administration — it sits on a pallet. Overhead scales with time on the job.
Recovering it against hours stops material-heavy jobs from being overpriced
(losing bids that should be won) and stops labor-heavy jobs from being
underpriced (winning bids that lose money).

`pct_of_direct` remains available as a configured alternative, because some
general contractors require bids structured that way.

### 5.3 The roll-up chain

```
direct_cost   = materials + burdened_labor + equipment + subcontractors
overhead      = total_labor_hours × overhead_rate_per_hour
contingency   = (direct_cost + overhead) × contingency_pct
break_even    = direct_cost + overhead + contingency
PRICE         = break_even ÷ (1 − target_margin_pct)
tax           = taxable_basis × rate
total         = PRICE + tax
```

`target_margin_pct` is bounded to `0 <= m < 0.95` at settings construction.
`price = break_even / (1 - margin)` diverges as margin approaches 1, and a
validation error naming the bound is far more useful than an overflow.

**Equipment and subcontractor costs in v1** are entered through the `generic`
assembly and carry `PriceRef`s with `source="book:manual"` and
`confidence="confirmed"` once the user supplies a figure and a date. They are
summed into `direct_cost` alongside materials. Dedicated equipment and
subcontractor line types are deliberately deferred — they add schema without
changing the arithmetic. Note that subcontractor cost carries **no labor hours**,
so it correctly attracts no overhead under the per-labor-hour method.

**Price is computed by division, never by multiplication.** Margin and markup
are distinct: a 20% markup yields a 16.7% margin. The UI displays both
permanently and adjacently — `margin 25% · equivalent markup 33.3%` — so the two
cannot be confused.

Contingency is risk cover, not profit, and is therefore inside `break_even` and
below the margin line.

`taxable_basis` includes materials always and labor only when `labor_taxable` is
configured true. It is never inferred from the ZIP code without an explicit
jurisdiction rule.

### 5.4 The honesty gate

If `annual_overhead` or `annual_billable_hours` is blank under the
`per_labor_hour` method (or `overhead_pct` under `pct_of_direct`), the engine
does **not** substitute an industry average.

- `overhead_rate` resolves to `unresolved`
- The roll-up halts at `direct_cost`
- The job renders as **"COST ONLY — not a price"**
- The gap report names the missing setting and links to `/settings`

This is the `PLACEHOLDER_BILLS` rule applied to the single number with the
greatest capacity to cause harm.

### 5.5 Profit versus margin

Gross margin is what the bid claims. Realised profit exists only once overhead
is genuinely recovered. Every job therefore stores estimated hours alongside a
field for actual hours per work item.

Nothing in this spec reads `actual_hours`. It is captured now because the
analytics sub-project — productivity factor by assembly, by trade, by crew — is
impossible to build retroactively without it.

---

## 6. Trade packs

### Format

An assembly is a YAML file declaring inputs, material formulas, labor
productivity, and field steps. Adding an assembly requires no Python.

```yaml
id: framing.wall.interior
trade: framing
name: Interior wall — wood stud
version: 1
unit: wall
inputs:
  - {key: length_ft,  label: Wall length,  unit: ft, type: number, min: 0}
  - {key: height_ft,  label: Wall height,  unit: ft, type: number, default: 9}
  - {key: spacing_in, label: Stud spacing, type: choice, choices: [12, 16, 24], default: 16}
materials:
  - {sku: 2X4-STUD,  qty: "ceil(length_ft * 12 / spacing_in) + 1", waste_pct: 10}
  - {sku: 2X4-PLATE, qty: "length_ft * 3",                          waste_pct: 10, rounding: none}
labor:
  - trade: carpenter
    soc: "47-2031"
    productivity_hr_per: 0.045
    quantity: "length_ft * height_ft"
steps:
  - "Snap layout lines for the bottom plate; verify square to adjacent walls."
  - "Cut plates to length; mark stud layout at {spacing_in}\" on center from the same end."
```

`rounding` (`up` | `none` | `quarter`, default `up`) is applied **after** waste.
Discrete materials round up — you cannot buy 0.6 of a stud. Continuous
materials measured in linear feet may use `none`. Concrete uses `quarter` to
match how ready-mix is actually ordered.

A single pack file feeds the takeoff, the material cost, the labor hours, and
the field instructions. One source, four outputs. This is why the Estimator core
was chosen as the first sub-project: the instruction library falls out of it.

### Expression evaluation

Formulas are evaluated by a **whitelist AST evaluator in `engine/expr.py`**.
`eval()` and `exec()` are never used.

- Permitted names: that assembly's declared input keys only.
- Permitted functions: `ceil, floor, round, min, max, abs, sqrt`.
- Permitted operators: `+ - * / // % **`, unary minus, comparisons.
- Anything else raises at **pack-parse time**, not at bid time.

This makes packs safe to author, diffable in git, and testable in isolation.

### Escape hatch

An assembly may declare `compute: <registered_function_name>` instead of
formula strings, resolving to a Python function in a registry. Reserved for
assemblies that genuinely exceed expressions (stair stringers, complex roof
cuts). No shipping pack uses it at launch; the mechanism exists so that a hard
assembly never forces a redesign.

### Packs shipped at launch

| Trade | Assemblies |
|---|---|
| Framing | Interior wall · Exterior wall · Floor joists · Header |
| Drywall & paint | Hang & finish · Tape and mud · Prime & paint walls · Ceilings |
| Concrete | Slab on grade · Footing · Flatwork · Pier |
| Generic | User-defined unit item (qty × unit cost, hr per unit) |

Every assembly ships with steps.

### Pack validation

`cli/validate_packs.py` asserts, for every pack: all formulas parse under the
whitelist evaluator; every referenced name is a declared input; every declared
input is used; every `sku` exists in the price book template; every labor line
has a valid SOC code; `steps` is non-empty. Runs in CI and at app startup.

---

## 7. Price providers

### Interface

```python
class PriceProvider(Protocol):
    name: str
    def material(self, sku: str, ctx: PriceContext) -> PriceRef | None: ...
    def labor(self, soc: str, ctx: PriceContext) -> PriceRef | None: ...
```

`PriceContext` carries `site_zip`, resolved metro/CBSA, `as_of` date, and the
staleness windows (per source since the 2026-08-30 revision). A provider returns `None` when it cannot answer. `None` from
every provider yields `confidence="unresolved"`.

### Resolution order (configurable)

1. `OneBuildProvider` — stub at launch; becomes live when an API key is set.
2. `BlsLaborProvider` — labor only. BLS OEWS wage by SOC × metro. Free, public.
3. `LocalBookProvider` — materials from the user's price book.
4. `BlsPpiEscalator` — adjusts a book cost by the relevant PPI commodity index
   from `quoted_on` to today; returns `confidence="escalated"`.

### Snapshotting — a correctness requirement

Every resolved `PriceRef` is **frozen onto the job at bid time.** Reopening a
March bid reprices at March's numbers, always. Prices are never re-fetched on
read.

"Reprice" is an explicit user action that creates a **new job revision** and
renders a price delta against the prior revision. This is what lets a contractor
see precisely what lumber did to their margin between bid and build — and it
delivers a slice of the analytics value inside sub-project 1.

### Caching

Provider responses are cached in the DB with a TTL. The cache serves offline
operation and rate-limit protection. Cache hits carry the original `as_of` date,
not the cache-write date.

### Price book

User-owned CSV, imported and reviewed in-app:

```csv
sku,item,unit,cost,supplier,quoted_on,confidence
2X4-8,2x4x8 SPF stud,ea,4.28,HomeDepot,2026-08-01,confirmed
DW-12,1/2" drywall 4x8,sheet,16.95,Local,2026-07-20,confirmed
CONC-B,Concrete 3000psi,cy,,,,seed
```

Rows shipped in the template carry `confidence: seed` and are excluded from all
math until the user supplies a cost and a date.

---

## 8. Persistence

**SQLite via SQLAlchemy 2.0**, single file in `instance/`. Backup is a file
copy. No server, no container.

| In the database | On disk as files |
|---|---|
| `jobs`, `work_items`, `material_lines`, `labor_lines` | `data/assemblies/**.yaml` |
| `price_book`, `price_cache` | `data/price_book.template.csv` |
| `job_revisions`, `actuals`, `settings` | |

### Pack versioning

Assemblies are git-versioned content and are never stored as database rows. But
a bid must survive the pack being edited later, so each work item stores
`assembly_id` **and the pack's content hash**.

- Reopening a bid reprices against the pack version it was bid with.
- Editing a pack marks affected open bids **"assembly revised — review"**.

This is the same reproducibility guarantee as the price snapshot, applied to the
math instead of the money.

### Backup discipline

A timestamped copy of the SQLite file is written before every price-book import
and every schema migration, following the `Backups/` convention already used by
`build_project_summit_dashboard.py`.

---

## 9. Web surface

```
/                      dashboard: open bids · gaps · stale prices · margin at risk
/jobs                  CRUD list
/jobs/<id>             bid editor — work items left, live roll-up right
/jobs/<id>/lineage     every number's origin
/jobs/<id>/proposal    client-facing print/PDF
/jobs/<id>/steps       field instruction runner
/price-book            import · review · staleness
/settings              burden · overhead · margin · tax
```

**Jinja + HTMX.** The roll-up updates as inputs change without a build step, a
bundler, or `node_modules`. Serves the offline requirement and keeps the app one
`pip install` from running.

**Forms are generated from pack `inputs`.** Adding an assembly YAML yields a
working input form, a priced takeoff, and field instructions with no template
authored. This is the payoff for expressing trade math as data.

**Two audiences, enforced by construction.** The internal bid view shows cost,
burden, overhead, and margin. The client proposal shows scope, allowances,
exclusions, and price — never cost or margin. These use **separate serializers**,
not merely separate templates, so a cost figure cannot leak into a client
document through a shared context object. A test asserts that the proposal
serializer's output contains no cost, burden, overhead, or margin key.

**`/lineage`** is Summit's DATA SOURCES & LINEAGE sheet rendered as a page: every
number on the bid, its source string, its `as_of` date, its confidence, and its
computation rule.

**The `explain()` macro.** Every page carries the box Summit puts on every
visual — Question · What you are looking at · How to read · Action.

---

## 10. Failure behaviour

Nothing fails silently. Nothing fails to zero. A missing number is a visible
hole with a name.

| Failure | Behaviour |
|---|---|
| Provider timeout or error | Fall back to cache, then book. Bid proceeds, marked **degraded**; the lineage shows the fallback source. Never blocks. |
| SKU absent from price book | Line resolves `unresolved`, excluded from math, named in the gap report. |
| Formula raises | Work item marked invalid, excluded from roll-up, displayed **with the failing expression**. |
| Overhead inputs blank | Roll-up halts at `direct_cost`; job renders "COST ONLY — not a price". |
| Pack fails to parse | Startup error and `validate_packs.py` failure. Never a runtime surprise mid-bid. |
| ZIP does not resolve to a metro | Labor resolves `unresolved`; user prompted to select a metro manually. |

### Degraded state

`degraded` is **computed by `quality.py`, never stored as a mutable flag**: a job
is degraded when any `PriceRef` on it was served from cache or fallback rather
than from its preferred provider. It is derived from the `source` strings already
on the lines, so it cannot drift out of sync with the data it describes.

### Data quality score

Computed, never asserted, following Summit's `DATA QUALITY SCORE`:

```
resolved_lines / total_lines, penalised by stale_lines and by any
unresolved job-level setting.
```

Displayed on the dashboard and on every bid. A bid below a configurable
threshold is flagged before it can be marked `bid`.

---

## 11. Testing

`engine/` is tested fully headless — no Flask, no database, no network.

**Golden fixtures.** A 20′ × 9′ interior wall at 16″ on centre produces an exact
stud count, plate length, labour hours, and total against a fixed price book.
Hand-verified once, then locked. These catch formula regressions months later.
One golden fixture per shipped assembly.

**Property tests.**
- Cost is monotonically non-decreasing in quantity.
- Waste never reduces material quantity.
- Margin round-trips: `price × (1 − margin) == break_even` within `Decimal`
  tolerance.
- Markup and margin conversions are mutually inverse.

**Provider tests.** Recorded HTTP fixtures. CI never touches the network. A
separate, manually-run suite exercises live BLS endpoints.

**The exclusion rule is an executable test.** A bid containing a `seed` or
`unresolved` price must produce a total *identical* to the same bid with that
line removed. This single test is the trust model made verifiable, and it is the
most important test in the suite.

**Architecture test.** No module under `engine/` imports `flask`, `sqlalchemy`,
or `webapp`.

---

## 12. Acceptance criteria

Sub-project 1 is complete when:

1. A user can create a job, add work items from all four trade packs, and
   receive a priced bid.
2. Every monetary value on that bid is traceable through `/lineage` to a source,
   a date, and a confidence level.
3. Labor rates resolve live from BLS for a given ZIP, and fall back cleanly to
   cache with no network.
4. A bid containing seed or unresolved prices excludes them from the total and
   names them in a gap report.
5. With overhead inputs blank, the job renders "COST ONLY — not a price".
6. Reopening a bid reproduces its original total exactly, after both the price
   book and the packs have changed.
7. "Reprice" produces a new revision with a visible price delta.
8. A client proposal contains no cost, burden, overhead, or margin figure.
9. Every shipped assembly has a passing golden fixture.
10. The full suite passes with no network access.

---

## 13. Downstream sub-projects

| # | Sub-project | Consumes from this spec |
|---|---|---|
| 2 | Scheduler and crews | `Job`, `WorkItem`, labor hours; writes `actuals` |
| 3 | Analytics | `actuals` vs estimates, revision price deltas, win/loss by margin |
| 4 | Field instruction runner (expanded) | Pack `steps`, QC checkpoints, photo evidence |
| 5 | 1build integration | Implements `OneBuildProvider` behind the existing interface |

Each gets its own brainstorm, spec, and plan.
