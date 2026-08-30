---
type: project
status: active
tags: [buildersim, manors, frontend, flask, htmx, measurement]
created: 2026-08-30
updated: 2026-08-30
---

# BuilderSim — Frontend Experience (Design Spec)

**Sequencing note.** The owner has explicitly chosen a frontend-first
sequence: build the contractor experience before SQLAlchemy persistence. This
inverts the order in the [Plan 2 spec](2026-08-30-persistence-web-surface-design.md)
(persistence → web) but builds the same surfaces, the same serializer
boundary, and the same trust rules. The Plan 2 spec remains the design of
record for persistence; nothing in it is silently reinterpreted here. What it
calls the "demo-data era" ends when its repos/services replace `webapp/demo.py`.

## 1. Purpose and user

A solo contractor or small trade company goes from **customer → measurements →
scope → materials + labor → estimate → review → client proposal** without
understanding the machinery. The complicated part — provenance, confidence,
gaps — is always one tap away, never in the way. The contractor can always
answer: *where did this number come from?*

## 2. Architecture (frontend phase)

```
webapp/
├─ __init__.py      Flask app factory — no DB, no persistence
├─ demo.py          DemoStore: in-memory jobs priced through the REAL engine
├─ viewmodels.py    MeasurementRef contract · ClientProposal allowlist serializer
├─ routes/          pages.py (dashboard, price book, settings)
│                   jobs.py (list, new, estimate, lineage, revisions, proposal, steps)
│                   measure.py (scan-flow state machine)
├─ templates/       base.html AppShell · components/macros.html · pages · measure/ states
└─ static/          css/app.css design system · vendor/htmx.min.js (vendored, offline)
```

- Server-rendered Jinja, progressively enhanced with HTMX. No SPA framework,
  no bundler, no CDN (offline is a core-spec hard requirement).
- `engine/` untouched and pure; `tests/test_architecture.py` still authoritative.
- **Demo data honesty:** every number on screen is engine output from labeled
  sample sources — the golden fixture price book, a June sample variant, and
  a recorded real BLS response (carpenter, Portland). Anything unsourced stays
  `unresolved` and renders as a named gap. Simulated scan values are labeled
  SIMULATED and cannot reach the engine until a person confirms them. A demo
  ribbon sits on every page: nothing is saved, nothing is real work.
- **Backend contract established:** when persistence lands, `DemoStore` is
  replaced by repos/services from the Plan 2 spec; templates, view models, and
  routes keep their shapes.

## 3. Screens and navigation

Bottom tab bar on phones, side rail ≥900px: **New job · Today · Jobs ·
Price book · Settings**.

| Surface | Route | Notes |
|---|---|---|
| Dashboard | `/` | active jobs, needs-attention (gaps, cost-only), recent, New job |
| Jobs | `/jobs/` | search + status filter, JobCard list |
| New job | `/jobs/new` | name/customer/ZIP → straight into measuring |
| Measure | `/jobs/<slug>/measure/` | scan state machine, §5 |
| Estimate | `/jobs/<slug>` | items + ledger left, internal roll-up right; gaps panel; quality meter |
| Lineage | `/jobs/<slug>/lineage` | every price AND every measurement: value · source · date · confidence · rule |
| Revisions | `/jobs/<slug>/revisions` | history with price deltas; explicit Reprice action (visibly not built yet); opening never reprices |
| Proposal | `/jobs/<slug>/proposal` | client document from the allowlist serializer; refuses cost-only |
| Field steps | `/jobs/<slug>/steps` | pack-derived instructions, mobile-first |
| Price book | `/price-book` | rows with supplier/date/confidence; seed = excluded |
| Settings | `/settings` | overhead, burden, staleness policy (read-only until persistence) |

Unbuilt capabilities (Reprice, CSV import, settings editing) appear as
disabled controls labeled "not built yet" — visible in the design, honest
about their state, never fake-functional.

## 4. Design system — "field ledger"

Job-sheet paper (`#FAF9F6`) + graphite ink (`#22303A`) + chalk-line blue
(`#2456A6`) for actions. Monospace carries all provenance (SKUs, SOC codes,
source strings, dates). **Safety orange (`#BC4318`) is reserved exclusively
for gaps and low confidence** — attention color always means "unsourced."
A gap renders as a dashed empty slot ("no sourced value"), never a zero; a
job with zero sourced lines shows "nothing sourced yet," never `$0.00`.
Signature element: the provenance chip — value and confidence tick travel
together everywhere a number appears. 44px touch targets, tabular numerals,
`prefers-reduced-motion` respected, visible focus states.

Shared components (Jinja macros): money · confidence_badge · status_badge ·
gap_badge · sim_badge · provenance · quality_meter · job_card ·
measurement_card. Plus CSS primitives: ledger table, rollup waterfall,
gap-slot, stage/viewfinder, step list, empty/error states.

## 5. Measure / scan flow

The one dark surface in the app (a viewfinder). Capture hardware is a later
dedicated subsystem; the states exist now, clearly labeled SIMULATED:

```
capability check ──supported──► permission ──allow──► ready ──► scanning
      │                             │                            (auto-advance)
      └──no hardware──► unsupported ◄──deny                          │
                            │                                    detected
                            ▼                                        │
                      manual entry ◄──────────────────────────► review
                                                                     │
                     per measurement: confirm · correct · rescan     │
                     low-confidence warning on camera estimates      │
                                                                     ▼
                                              apply confirmed → estimate
```

All fourteen required states map onto these screens (device check,
permission, start, in-progress guidance, detected-geometry placeholder,
extracted measurements, confidence, source, confirm, rescan, manual correct,
unsupported fallback, low-confidence warning, save/continue).

Rules the flow enforces (tested):

- An **unverified value never feeds the engine** — `apply` refuses until Wall
  A's measurements are confirmed or corrected.
- A low-confidence camera estimate is visually flagged and demands explicit
  confirmation or correction; it never silently becomes trusted input.
- Manual entry is real functionality: the contractor is the source, and the
  lineage records `manual:web-form`, method "Entered by hand".
- A correction becomes the value of record, marked `corrected · manual`.

## 6. Measurement provenance contract (frontend-only)

`webapp/viewmodels.MeasurementRef` — the conceptual twin of `PriceRef`,
extending "never invent a number" from prices to physical dimensions:

```
value · unit · source · method · captured_at · confidence · verification_status
method   ∈ manual | laser | lidar_roomplan | arcore_depth | rgb_metric_depth | imported_plan
confidence ∈ high | medium | low
verification_status ∈ unverified | confirmed | corrected
usable  = verification_status ∈ {confirmed, corrected}
```

This is **not** the durable domain model — that is designed later, around
this UX. The future provider boundary the frontend assumes:

```
MeasurementProvider (RoomPlan / ARCore / RGB-depth / plan import / laser)
        ↓ returns
MeasurementRef-shaped results with provenance + confidence
        ↓
contractor confirms / corrects / rescans   (the trust gate)
        ↓
structured BuilderSim inputs (assembly input keys)
```

The frontend never cares which provider produced a measurement — only its
provenance fields. `METHODS_REQUIRING_CONFIRMATION` marks camera-derived
methods whose raw output is never trusted regardless of reported confidence.

## 7. Future measurement architecture (documented, NOT implemented)

Preferred sensor-backed paths: **Apple RoomPlan + LiDAR** on supported Apple
hardware; **ARCore Depth** on supported Android hardware. Potential RGB-only
research path: an open-source metric depth model — **Depth Anything V2
Small** is a candidate for later evaluation. No models downloaded, no
PyTorch, no CV code, no training in this phase.

**Calibration research hypothesis (future, recorded here on purpose):**
ordinary regression is not the primary mechanism for deriving dimensions from
arbitrary RGB images — but once verified field observations accumulate
(`predicted_dimension`, `true_laser_dimension`, `device_type`,
`capture_distance`, `angle`, `lighting`, `measurement_method`, room/material
characteristics), statistical or ML calibration could learn systematic error
per device/method and improve predictions. The confirm/correct loop in §5 is
what will generate that dataset. This is future research, not current scope.

## 8. Proposal boundary

`ClientProposal` is built by allowlist, field by explicit field; it never
receives engine objects, so a template cannot reach internals by attribute
access. It contains: business identity, client, site, date, proposal number,
scope lines (name · work · physical dimensions — no dollar figures, no
hours), exclusions (gaps reworded for a client: "priced separately"), single
price, tax, total, terms. A cost-only job **refuses** to produce a proposal.
Tests enforce: exact recursive key allowlist, forbidden-substring scan
(cost, burden, wage, rate, overhead, margin, markup, break_even, contingency,
hours, confidence, source, direct, comp), and a rendered-page scan proving the
internal dollar amounts and vocabulary are absent from the client sheet.

## 9. Test strategy (all offline, in the default suite)

39 webapp tests alongside the untouched 84 engine tests:

- every route renders; every page carries the demo ribbon; 404s work
- all scan states render; unknown states 404
- demo numbers are engine output (kitchen prices; unresolved lines excluded
  with `extended=None`; cost-only job shows COST ONLY; revision delta real)
- measurement trust: unverified ⇒ unusable; `apply` refuses unconfirmed;
  confirmed measurements build a real engine-priced work item
- proposal safety: the three-layer test of §8 plus cost-only refusal

## 10. Out of scope for this phase

SQLAlchemy persistence and schema (Plan 2 spec) · camera/LiDAR/ML
implementation, model downloads, PyTorch · 1build · HUD crosswalk ·
productivity tuning · scheduling/analytics · estimator math changes ·
authentication/multi-user · PDF export · lifting the Manors.ai freeze.

## 11. Open items

1. Settings and price book are read-only until persistence; editing arrives
   with Plan 2's repos.
2. Reprice in the UI is a visible disabled action; wiring it is Plan 2 work
   (the revision history already demonstrates deltas from sample books).
3. The `apply` flow currently maps confirmed measurements to one interior-wall
   work item; generalizing measurement→assembly mapping is a design task for
   the persistence phase, when work items become editable.
