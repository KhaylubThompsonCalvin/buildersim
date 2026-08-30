---
type: project
status: planning
tags: [buildersim, estimating, persistence, sqlalchemy, flask, htmx]
created: 2026-08-30
updated: 2026-08-30
---

# BuilderSim — Persistence + Web Surface (Design Spec)

**Sub-project 1, Plan 2 of 2.** Plan 1 delivered the pure estimating engine and
CLI. This spec designs what wraps it: SQLite persistence, immutable bid
revisions, explicit reprice, client-safe serialization, and the thin
Flask + Jinja + HTMX delivery layer.

Its gate is acceptance criteria 6, 7, and 8 of the
[estimator-core spec](2026-08-09-builder-estimator-core-design.md) §12.

---

## 1. Purpose

A bid is a promise. Once a contractor hands a number to a client, that number
must be recoverable exactly — next week, next quarter, after lumber moves 30%,
after the framing pack gets a better waste formula. Plan 2 makes bids durable
without making them mutable: **the database remembers what was promised; only
an explicit, visible action produces a new number.**

Everything else — the web pages, the price cache, the actuals log — exists to
serve or protect that guarantee.

## 2. Invariants

Carried forward from Plan 1, extended through persistence. These are enforced
by tests, not convention.

1. **Never invent a number.** `seed` and `unresolved` values stay excluded
   from arithmetic and appear as named gaps — through serialization, through
   the database, through every template. Persistence must round-trip a `None`
   `extended` as `None`, never as `0`. The Plan 1 enforcement test
   (`tests/test_rollup.py::test_seed_line_does_not_change_the_total`) gains a
   round-trip twin: persist, reload, same total.
2. **`engine/` stays pure.** No module under `engine/` imports `flask`,
   `sqlalchemy`, or `webapp`. `tests/test_architecture.py` remains
   authoritative and untouched. The database and web app wrap the engine;
   nothing moves inside it.
3. **Sealed revisions are immutable.** No UPDATE or DELETE path exists for a
   sealed revision's snapshot or totals. Corrections are new revisions.
4. **Reads never write.** Opening, viewing, listing, or printing a bid never
   resolves a price, touches a provider, or mutates state. Repricing is a POST.
5. **All money is `Decimal`**, serialized as strings in JSON snapshots and
   stored as TEXT in SQLite — never floats, never REAL columns.
6. **Nothing fails silently.** A snapshot that cannot be read is an error with
   a name, never a re-derivation from today's prices.

## 3. Architecture

```
buildersim/
├─ engine/                  UNCHANGED PURITY — see §3.1 for the two touches
├─ webapp/
│  ├─ __init__.py           app factory; runs migrations (after backup) at startup
│  ├─ config.py             instance path, DB URL, thresholds
│  ├─ db.py                 SQLAlchemy 2.0 engine/session setup
│  ├─ orm.py                ORM table classes (§5) — the ONLY module defining tables
│  ├─ migrations/           ordered, numbered migration scripts (§10)
│  ├─ safety.py             timestamped DB backup before import/migration (§10)
│  ├─ repos.py              persistence operations: draft CRUD, seal, load revision
│  ├─ services.py           orchestration: price a draft, seal, reprice (§7)
│  ├─ providers.py          DbCacheProvider + caching chain wrapper (§3.2)
│  ├─ serializers.py        InternalBidView · ClientProposal (§8)
│  ├─ routes/               Flask blueprints, one per surface (§9)
│  ├─ templates/            Jinja + HTMX; explain() macro
│  └─ static/
├─ instance/                buildersim.sqlite + Backups/   (gitignored)
└─ tests/                   extends the Plan 1 suite; still no network
```

Dependency direction: `webapp → engine`, never the reverse. `cli/` continues
to work with no database — the JSON-file path from Plan 1 is not removed.

### 3.1 The only engine touches Plan 2 makes

Two, both narrow, both spec'd here so they are deliberate:

1. **Caller-supplied identity.** `assemble.build_job` currently mints fresh
   UUIDs on every call, which breaks persistence identity (repricing a work
   item would orphan its actuals). `build_job` gains optional `job_id` and
   per-item `id` passthrough in the spec dict; behavior with them absent is
   unchanged. No new imports.
2. **Per-source staleness** (§11). Replaces the single `staleness_days` int
   with a windows mapping in `JobSettings`/`PriceContext` and a prefix-match
   lookup in `quality.py`. This is a spec change to the estimator core and is
   back-ported into the 2026-08-09 spec in the same commit as this document.

Anything else that looks like it needs an engine change during implementation
is a design error to bring back here first.

### 3.2 The price cache without breaking purity

`PriceProvider` is a structural `Protocol`, so the cache is a provider that
happens to live in `webapp/`:

- `DbCacheProvider` reads `price_cache` rows and answers like any provider.
  Cache hits carry the **original** `as_of`, never the cache-write time.
- A `CachingChain` wrapper records every live provider answer into
  `price_cache` after resolution.
- `cli/` and tests keep injecting plain `ProviderChain` — the engine never
  knows the cache exists.

## 4. Persistence boundary — what is a row, what is a document

The engine's priced `Job` is a tree of **frozen pydantic models**. Flattening
that tree into fully normalized line tables would mean maintaining a parallel
ORM schema of every engine model — a second schema that can drift from the
first, with JOINs reassembling what pydantic already serializes losslessly.

So the boundary is: **relational where the app queries, document where the
engine owns the shape.**

| Relational (queried, mutable) | Document (owned by the engine, immutable) |
|---|---|
| job header, status, current revision | sealed revision snapshot = the full priced `Job` as JSON |
| draft work-item rows (the bid editor's working state) | sealed `Rollup` and bid-time `GapReport` inside the same snapshot record |
| price book, price cache | |
| actuals, app settings | |
| revision headers with denormalized totals for lists/dashboards | |

Assemblies remain YAML files on disk, referenced by `assembly_id` +
`pack_hash`, exactly as in Plan 1. Packs are never stored as rows.

## 5. Entity / revision model

```
jobs                    id · name · client · site_zip · status · created_at
                        current_revision_id (nullable) · updated_at

draft_items             id · job_id · position · assembly_id · name
                        inputs_json · waste_pct_override
                        -- the bid editor's working state; priced on demand,
                        -- never a record of anything promised

job_settings_draft      per-job working settings (overhead, margin, tax, …)

job_revisions           id · job_id · revision_number · parent_revision_id
                        reason: sealed | repriced
                        created_at · engine_schema_version
                        snapshot_json          -- full priced Job + Rollup + GapReport
                        -- denormalized, read-only convenience columns:
                        direct_cost · price · total · cost_only · quality_score
                        -- INSERT-only. No update/delete path in repos.py.

price_book              sku · item · unit · cost · supplier · quoted_on · confidence
price_cache             provider · kind(material|labor) · key · metro
                        payload_json(PriceRef) · fetched_at · ttl_seconds
actuals                 id · job_id · work_item_id · soc_code
                        actual_hours · recorded_on · note   -- append-only
app_settings            burden fractions · overhead defaults · staleness windows
                        · quality threshold
schema_version          single row; migration bookkeeping (§10)
```

Notes:

- `draft_items.inputs_json` stores raw inputs only — no prices. A draft has no
  promised numbers; the editor prices it live through the chain.
- `job_revisions.snapshot_json` embeds the work items **with their frozen
  `PriceRef`s**, the sealed `Rollup`, and the bid-time `GapReport`. The
  denormalized columns exist so `/jobs` and the dashboard never parse
  snapshots; they are written once at INSERT and are provably derivable from
  the snapshot (tested).
- `actuals` references `work_item_id` from the sealed snapshot — stable only
  because of the caller-supplied-identity change in §3.1.

### Job lifecycle

```
draft ──(seal: "mark as bid")──► revision 1 ──(reprice)──► revision 2 …
  ▲                                   │
  └──────(reopen for editing)─────────┘   reopening copies the revision's
                                          inputs back into draft_items;
                                          the revision itself is untouched
```

`jobs.status` continues to use the Plan 1 vocabulary
(`draft | bid | won | lost | complete`). Sealing sets `bid` and writes
revision 1. Won/lost/complete are header-only transitions — no new revision,
no repricing.

## 6. Snapshot & reproducibility strategy (criterion 6)

**Persist both the inputs and the outcome; recompute only to verify.**

The snapshot stores the complete priced `Job` (every `PriceRef` frozen, every
`pack_hash` recorded) **and** the sealed `Rollup`. On reopening a revision:

1. Deserialize the snapshot. Display the **sealed** totals — they are the
   record of what was promised.
2. Recompute `rollup(job)` from the deserialized tree and compare to the
   sealed `Rollup`.
3. On mismatch, display the sealed numbers and a loud, named
   **ENGINE DRIFT** warning with both values. Never silently substitute
   either number for the other.

Why both, when the rollup is a pure function of the snapshot?

- Persisting only inputs makes historical totals hostage to engine bug-fixes:
  fixing a rounding defect would retroactively change what a sealed bid
  "always said." A promise does not change because the calculator improved.
- Persisting only outputs loses the lineage tree that `/lineage` and reprice
  need.
- Persisting both costs a few KB and turns engine drift from an invisible
  hazard into a visible, named condition — the same honesty posture as the
  gap report.

Reproducibility therefore does **not** depend on today's price book, today's
packs, today's providers, or the network. Criterion 6's test mutates all of
them after sealing and asserts the reopened totals are byte-identical.

The bid-time `GapReport` is sealed with the snapshot as the record of what was
known then. Staleness, however, is a property of *now*: the UI additionally
shows a freshness assessment computed against the viewing date, labeled as
such, alongside — never instead of — the sealed report.

**Snapshot versioning.** Each revision records `engine_schema_version`. The
snapshot loader must read every historical version, verified by committed
fixture snapshots per version (the same golden-fixture discipline as the
packs). A snapshot the loader cannot parse is a named error (§13), never a
rebuild.

## 7. Reprice lifecycle (criterion 7)

Reprice is a **POST-only, explicit action** from a sealed revision:

1. Load the parent revision's snapshot.
2. Hold the physical scope fixed: same work items, same inputs, same takeoff
   quantities, same hours, same `pack_hash` — the quantities come from the
   snapshot, not from re-running takeoff against today's packs.
3. Re-resolve every `PriceRef` (materials and wages) through the current
   chain. Values that resolve to `seed`/`unresolved` today are excluded and
   gapped, exactly as at first pricing.
4. Run the roll-up. Write a new immutable revision:
   `revision_number = parent + 1`, `parent_revision_id` set,
   `reason = "repriced"`.
5. Render the delta view: old price, new price, absolute and percent change,
   and a per-line delta table sorted by impact — "what lumber did to the
   margin," line by line.

Holding quantities fixed is deliberate: it isolates **market movement** from
**scope change**, which is the only way the delta is meaningful. If the pack
on disk has changed since sealing (`pack_hash` mismatch), the reprice view
flags **"assembly revised since this bid — review"** but does not apply the
new math. Adopting revised pack math is an *edit*: reopen to draft, rebuild,
seal — a new revision whose delta is understood to include scope change.

**Never on read:** no GET route resolves prices. The criterion-7 test suite
includes a spy-provider test asserting that opening and viewing a sealed
revision makes zero provider calls.

## 8. Serializer / security boundary (criterion 8)

Two audiences, enforced by construction, not by template discipline.

`webapp/serializers.py` defines two view models built from a revision
snapshot:

- **`InternalBidView`** — everything: lines, costs, burden, overhead,
  contingency, margin + equivalent markup, gaps, lineage, quality.
- **`ClientProposal`** — built by **allowlist**: each field is explicitly
  copied, field by field. It never receives, wraps, or passes through the
  `Job`/`Rollup` objects, so a template cannot reach internals via attribute
  access on a shared context object.

`ClientProposal` contains, in v1:

```
business identity · client · site · date · proposal number (job + revision)
scope lines: name · description · quantity · unit        (no dollar figures)
exclusions & allowances (from named gaps, reworded — see below)
PRICE (single figure) · tax · total
terms text (from app settings)
```

Decisions against indirect leaks:

- **No per-line dollar amounts.** A line's `extended` is internal cost, not
  client price; showing it invites back-computing margin. v1 shows one price.
  (Per-line *pricing* would require distributing overhead and margin across
  lines — a real feature, out of scope here.)
- **No hours, no rates.** Hours × any published wage table reverse-engineers
  labor cost. Scope lines carry physical quantities only (sf, lf, ea).
- **Gaps are reworded, not exposed.** An unresolved wage line surfaces to the
  client as a named exclusion ("Item X to be priced separately"), never as
  the internal gap text with source strings and confidence vocabulary.
- **A proposal cannot be generated from a `cost_only` revision** or one whose
  price is `None`. The route refuses with an internal-facing message naming
  the blocking gaps. A cost-only figure handed to a client *is* an invented
  price.

**The enforcement test** (criterion 8), on the serialized proposal output:

1. **Exact allowlist:** the set of keys, recursively, equals the documented
   allowlist — nothing more. New fields require a test change, on purpose.
2. **Blocklist scan, defense in depth:** no key at any depth contains any of
   `cost`, `direct`, `burden`, `wage`, `rate`, `overhead`, `margin`,
   `markup`, `break_even`, `contingency`, `hours`, `confidence`, `source`.
3. **Value scan:** the internal-only monetary figures of the fixture revision
   (direct cost, burdened rates, overhead, break-even) do not appear anywhere
   in the rendered proposal output, as Decimal-string or formatted.

Test 1 runs on the serializer output; test 3 runs on the rendered template
too, so a template regression is also caught.

## 9. Web delivery layer

Thin Flask + Jinja + HTMX, per the core spec §9. Blueprints:

| Route | Method(s) | Notes |
|---|---|---|
| `/` | GET | dashboard: open bids · gaps · stale prices · quality below threshold |
| `/jobs` | GET/POST | list + create |
| `/jobs/<id>` | GET | bid editor (draft) or sealed-revision view; **never reprices** |
| `/jobs/<id>/price` | POST | price the draft (HTMX partial: live roll-up panel) |
| `/jobs/<id>/seal` | POST | seal draft → new revision |
| `/jobs/<id>/reprice` | POST | §7; confirm dialog states it creates a revision |
| `/jobs/<id>/revisions` | GET | revision history with deltas |
| `/jobs/<id>/lineage` | GET | every number's source · date · confidence · rule |
| `/jobs/<id>/proposal` | GET | client document from `ClientProposal` only |
| `/jobs/<id>/steps` | GET | field instructions from the sealed snapshot's packs |
| `/jobs/<id>/actuals` | POST | append actual hours (§12) |
| `/price-book` | GET/POST | import (backup first, §10) · review · staleness |
| `/settings` | GET/POST | burden · overhead · margin · tax · staleness windows |

Conventions:

- Draft editing prices through `/jobs/<id>/price` as an HTMX POST — the "live
  roll-up while typing" experience is a sequence of explicit POSTs, keeping
  invariant 4 (reads never write) exact rather than approximate.
- Forms are generated from pack `inputs`, as specified in the core spec.
- Every page carries the `explain()` macro box.
- The internal bid view renders from `InternalBidView`; the proposal renders
  from `ClientProposal`; no template receives a raw engine object.

New dependencies: `flask`, `sqlalchemy` (2.0), `jinja2` (with Flask). HTMX is
a single vendored static file — no node, no bundler. Nothing else.

## 10. Database backup & migration safety

Summit's rule, made structural:

- `webapp/safety.py::backup_before(db_path, label)` copies the SQLite file to
  `instance/Backups/buildersim-<YYYYMMDD-HHMMSS>-<label>.sqlite` and returns
  the path. It is called by exactly two code paths — price-book import and
  the migration runner — and both **fail closed**: if the backup cannot be
  written, the operation does not run.
- Migrations are ordered, numbered scripts in `webapp/migrations/`
  (`0001_initial.py`, …), each an idempotence-checked `upgrade(connection)`.
  A one-row `schema_version` table records the applied number. The app
  factory applies pending migrations at startup — backup first when the DB
  file already exists.
- **No Alembic in v1.** For a single-file, single-user SQLite with a full
  copy taken before every migration, Alembic's machinery (env scripts,
  autogenerate, version graph) is weight without payoff, and autogenerate in
  particular invites unreviewed schema drift. The numbered-script runner is
  ~40 lines and fully testable. If the schema ever needs branching or
  downgrades, adopting Alembic then is a contained swap — recorded as the
  designated exit, not a rewrite.
- Tested with `tmp_path` databases: backup exists and is byte-identical
  before mutation; failed backup aborts the import/migration; migration
  failure leaves `schema_version` unadvanced and reports the backup path to
  restore from.

## 11. Per-source staleness (spec change, back-ported)

**Problem.** The core spec's single window (`staleness_days`, default 90)
flags every BLS OEWS wage as stale forever: OEWS publishes **annually** (May
reference date, released ~10 months later), so a perfectly current wage is
routinely 10–22 months old. A staleness flag that is always on is noise, and
noise trains the user to ignore the one honesty signal staleness exists to
give.

**Design.** Staleness windows become a per-source mapping with longest-prefix
match on the `PriceRef.source` string, which already encodes provenance
(`bls:oews:…`, `book:…`, `cache:…`):

```python
class JobSettings(BaseModel):
    staleness_windows: dict[str, int] = {
        "default": 90,        # book prices, manual entries
        "bls:oews": 730,      # see rationale below
        "bls:ppi": 90,
    }
```

- `quality.py` resolves each ref's window by longest matching key prefix,
  falling back to `"default"`. `PriceRef.is_stale(today, window_days)` is
  unchanged — the policy chooses the window, the ref applies it.
- `PriceContext` carries the same mapping (providers may consult it when
  deciding whether cached data is servable).
- The mapping is editable in `/settings` and snapshots with the job like
  every other setting, so a sealed bid's staleness assessment is reproducible.

**Why 730 for `bls:oews`.** The correct question is "should a newer vintage
exist?" A May-Y reference figure is published around April Y+1 and remains
the newest available until roughly April Y+2 — up to ~23 months old while
still being the best data on earth for that wage. 730 days is the smallest
round window that never flags a current vintage; a wage older than that means
a release was missed and the flag is meaningful. This is a tunable default
with a documented basis, not an invented precision.

**Back-port.** The 2026-08-09 core spec states the global-window behavior in
§4 (PriceRef staleness paragraph and `JobSettings.staleness_days`). Those
passages are revised in the same commit as this document, with a dated note,
so the source of truth never disagrees with this design. The staleness
*semantics* — orthogonal to confidence, included in math, flagged, lowers the
score — are unchanged.

**Compatibility.** `staleness_days` is removed rather than kept as a
deprecated alias — nothing persisted exists yet, Plan 1's JSON job files are
test fixtures under our control, and a silently-honored legacy field is how
two sources of truth happen.

## 12. Actuals boundary

Purpose here is narrow: capture what sub-project 3 cannot reconstruct later,
and nothing else.

- Append-only `actuals` rows: `job_id`, `work_item_id` (from the sealed
  snapshot), `soc_code`, `actual_hours` (Decimal), `recorded_on`, `note`.
- Written from `/jobs/<id>/steps` (the field surface) and `/jobs/<id>/actuals`.
- **The engine never reads actuals.** No estimate, roll-up, or quality score
  consumes them. No variance view, no productivity feedback, no analytics —
  that is sub-project 3, which will read these rows.
- Unknown hours are absent rows, never zeros. A crew that didn't log is a
  gap, not a 0-hour miracle. (The same rule as everywhere else.)
- Productivity-rate tuning against these actuals remains explicitly out of
  scope (core spec open item #3).

## 13. Failure modes

Extending the core spec's table — nothing fails silently, nothing fails to
zero:

| Failure | Behaviour |
|---|---|
| Snapshot fails to parse (corruption, unknown schema version) | Revision page shows a named error with the revision id and stored `engine_schema_version`. Denormalized header totals still display, labeled "from header — snapshot unreadable." **Never** re-derived from current prices. |
| Recomputed rollup ≠ sealed rollup | Sealed numbers display; loud **ENGINE DRIFT** banner shows both values and the engine versions. Nothing is overwritten. |
| Reprice attempted on a draft | Refused — there is no promised number to delta against. Seal first. |
| Proposal requested for `cost_only` / price `None` revision | Refused with the blocking gaps named (internal view only). |
| Pack file changed since sealing (`pack_hash` mismatch) | Sealed views render from the snapshot regardless. Reprice and reopen-to-draft flag "assembly revised — review." |
| Pack file *deleted* since sealing | Sealed views still render (snapshot is self-contained). `/steps` for that item reports the pack unavailable rather than showing wrong-version steps. |
| Backup write fails | Import/migration does not run. Error names the backup path attempted. |
| Migration script raises | `schema_version` unadvanced; startup halts with the restore path. Better down than wrong. |
| DB locked / concurrent draft edit (two tabs) | Optimistic check on `jobs.updated_at`; losing write is rejected with "draft changed since you loaded it," not merged. Single-operator makes this rare, not impossible. |
| Provider timeout during draft pricing or reprice | Plan 1 chain behavior unchanged: fall back cache → book → unresolved gap. A reprice degraded by fallbacks says so in the delta view. |

## 14. Test strategy

All persistence tests run against `tmp_path` SQLite files; the suite still
never touches the network.

**The trust tests (map to criteria in §15):**

- **Round-trip exclusion** — seal a bid containing a `seed` line; reload from
  DB; total identical to the sealed total and to the same bid minus that
  line. The Plan 1 exclusion test, proven through persistence.
- **Reproducibility golden** — build and seal a bid; then mutate the price
  book, edit a pack file (changing its hash *and* its math), and swap the
  provider chain for one returning different wages; reopen. Sealed totals,
  lines, and `PriceRef`s are exactly the originals.
- **No silent reprice** — a spy provider chain wired into the app; GET every
  read route for a sealed revision; assert zero provider calls and zero DB
  writes.
- **Reprice lifecycle** — seal at book A, reprice under book B: parent
  revision intact and byte-identical, child has `parent_revision_id`,
  `reason="repriced"`, delta equals the hand-computed difference; quantities
  and hours identical across both revisions.
- **Proposal safety** — the three-layer test of §8 (exact allowlist ·
  blocklist scan · internal-value scan on rendered output), plus refusal on
  `cost_only`.
- **Immutability** — `repos.py` exposes no update/delete for revisions;
  a direct-SQL tamper attempt is out of scope (single-user local file), but
  the repository API is asserted append-only.

**Structural tests:**

- Architecture test unchanged and still passing (engine purity).
- Denormalized revision columns provably equal the snapshot's values.
- Snapshot version fixtures: one committed fixture per
  `engine_schema_version`; the loader reads all of them.
- Backup discipline (§10): created before mutation, byte-identical, fail-closed.
- Migration runner: fresh DB, sequential apply, failure leaves version
  unadvanced.
- Per-source staleness: a 400-day-old `bls:oews` wage is not stale; a
  100-day-old `book:` price is; longest-prefix beats `"default"`; window
  mapping snapshots with the job.
- Cache provider: hit carries original `as_of`; expired TTL falls through the
  chain; cache layer absent (CLI path) still works.

**Golden fixtures** for the reprice delta and the proposal document,
hand-verified once and locked, per Plan 1 discipline.

## 15. Acceptance criteria mapping

| Core spec §12 | Satisfied by | Proven by |
|---|---|---|
| 6 — reopen reproduces original total after book **and** packs change | Snapshot-of-record (§6): sealed revision embeds frozen `PriceRef`s, quantities, `Rollup`; reads never re-resolve | Reproducibility golden; no-silent-reprice spy test |
| 7 — reprice is explicit, creates a revision, shows a delta | Reprice lifecycle (§7): POST-only, parent preserved, `reason="repriced"`, delta view | Reprice lifecycle test; delta golden fixture |
| 8 — proposal contains no cost/burden/overhead/margin | Allowlist `ClientProposal` serializer (§8); no raw engine objects in templates; cost-only refusal | Three-layer proposal safety test |

Criteria 1–5, 9, 10 (already met in Plan 1) are regression-guarded: the
existing 84-test suite must remain green, and the round-trip exclusion test
extends criterion 4 through the database.

## 16. Out of scope

Explicitly not in Plan 2:

- Implementing any of this — this is the design spec; the implementation plan
  is a separate, subsequent deliverable.
- 1build integration (sub-project 5); the stub stays a stub.
- Completing the HUD ZIP→CBSA crosswalk.
- Tuning productivity rates against actuals; any analytics over actuals
  (sub-project 3).
- Per-line client pricing (distributing overhead/margin across lines).
- PDF generation for the proposal — v1 is a print-styled HTML page.
- Multi-user, auth, roles, cloud deployment (core spec non-goals).
- Scheduler/crew features (sub-project 2).
- Any change to the Manors.ai governance freeze.

## 17. Unresolved questions

1. **OEWS window default.** 730 days has a documented basis (§11) but is an
   owner-tunable judgment call, like the productivity rates. Confirm or
   adjust at implementation review.
2. **Proposal scope-line quantities.** v1 shows physical quantities on scope
   lines. If the owner prefers a pure narrative scope (some contractors do,
   precisely to avoid unit-price shopping), that is a template variant, not a
   serializer change — decide when the first real proposal is rendered.
3. **Draft autosave cadence.** HTMX per-field POST vs explicit save button
   for `draft_items`. UX preference with no correctness stakes; default plan
   is per-field POST with the optimistic-concurrency check.
4. **Quality threshold gate.** The core spec flags bids below a quality
   threshold before they can be marked `bid`. Blocking vs warn-and-confirm at
   seal time is an owner call; default plan is warn-and-confirm (a hard block
   invents a policy the owner never set).
