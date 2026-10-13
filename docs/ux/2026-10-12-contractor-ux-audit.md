# Contractor UX audit, framework, and plan (2026-10-12)

Branch `ux/contractor-flow` from `971762b` (`feat/design-refresh-walkthrough`). Owner-authorized Production Mode sprint: Claude audits and implements low-risk, reversible UX changes; every implementation is AI-completed work, logged as Learning Debt in the owner's vault, not evidence of the owner's own skill.

Evidence labels (from the owner's `studying-a-product` method): **VERIFIED** (seen in the repo, a measured run, or a dated public source) · **INFERRED** (reasoned from verified facts) · **HYPOTHESIS** (untested; names its test) · **GAP** (unknown, never a zero). The brother walkthrough is the first real user evidence; until then, every claim about what a contractor needs is a HYPOTHESIS.

## 1. Current truth

| Area | State | Evidence |
|---|---|---|
| Estimating engine, rollup, provenance, gaps | working; tests pass | VERIFIED: full suite green at `971762b` |
| Jobs, estimate, lineage, revisions, reprice | working | VERIFIED: routes `webapp/routes/jobs.py`, audit J5 to J7 |
| Measure, simulated scan path | working (7 clicks after the job form) | VERIFIED: survey of `webapp/routes/measure.py`, state templates |
| Measure, **by hand** (tape or laser) | **dead end**: entries are saved as `manual.N`, but "Add confirmed to estimate" only accepts `wall_a.length` and `wall_a.height`, so it always fails with "record Wall A first" | VERIFIED: `measure.py:171-185`, `services/jobs.py:459`; audit J4 FAIL on desktop and mobile |
| Customers | two unconnected ideas: the job's free-text "Customer" and invited portal accounts (Admin, Users, Manage, Assign job) | VERIFIED: `models.py:201,205`, `admin.py:173` |
| Schedule, crews | working, but only reachable through Admin or a dashboard link that appears only on days with scheduled work | VERIFIED: survey §1 |
| Analytics (reports) | working; reachable only through Admin | VERIFIED |
| Native iOS/Android capture | software exists (providers, device API); physical tests blocked | VERIFIED: `services/measurement.py:238,261` |
| Frozen or awaiting the owner | V1 acceptance and merge; Manors.ai freeze; Android build; hardware tests | VERIFIED: vault `01 Projects/manors.ai/overview.md` |

### False or misleading text (P0: incorrect information)
- `job_new.html:7` "Created in demo memory only - it will not survive a restart" (jobs are saved to the database).
- `measure/manual.html` "Manual entry is fully working" (it cannot reach the estimate).
- `measure.html:11,23-25` scanning is "a later subsystem", providers "plug in here later" (the iOS and Android providers exist; they are not field-tested).
- `measure/permission.html` "Measurements stay on this device" (they are saved to the job on the server).
- `measure/review.html` an always-on SIMULATED badge, even for hand-entered numbers.

## 2. Baseline (scripts/ux_audit.py, label `before`, desktop 1280 and mobile 390, isolated demo database, email to the outbox)

| ID | Journey (from the signed-in dashboard) | Done? | Clicks | Typed fields | Page loads |
|---|---|---|---|---|---|
| J1 | Open the job that needs attention | yes | 1 | 0 | 1 |
| J2 | Add a customer (portal invitation) | yes | 3 | 1 | 3 |
| J3 | Create a job | yes | 2 | 3 | 2 |
| J4 | Measure Wall A by hand into the estimate | **no** (dead end after 6 clicks) | 6 | 4 | 1 |
| J4s | Same, by simulated scan (from the survey, not timed by the harness) | yes | 7 | 0 | 1 |
| J5 | Open an estimate | yes | 2 | 0 | 2 |
| J6 | See where the numbers come from | yes | 3 | 0 | 3 |
| J7 | Review the proposal | yes | 3 | 0 | 3 |
| J8 | See the schedule | yes (via Admin) | 2 | 0 | 2 |
| J9 | Find actual costs, then reports | yes (reports via Admin) | 5 | 0 | 5 |

Desktop and mobile counts were identical. The automated accessibility checks (labels, names, alt text, one h1, duplicate ids, horizontal overflow, tap sizes) found no blocking issue on the pages visited; that is a narrow automated check, not an accessibility audit (GAP: screen-reader and contrast review).

Observed but not counted: on mobile the bottom bar already holds 6 items; the estimate table clips its Source column (it scrolls sideways); the job page shows 7 equal buttons (Measure, Lineage, Revisions, Field steps, Actuals, Schedule, Client proposal) with no order or status.

## 3. Design framework (proposed; reusable)
Sources: interaction cost, "the sum of efforts, mental and physical" ([NN/g](https://www.nngroup.com/articles/interaction-cost-definition/), seen 2026-10-12); progressive disclosure, deferring secondary options ([NN/g](https://www.nngroup.com/videos/progressive-disclosure/), seen 2026-10-12); WCAG 2.2 SC 2.5.8, 24 by 24 CSS px targets at AA ([Deque](https://dequeuniversity.com/rules/axe/4.8/target-size), seen 2026-10-12). Public construction-software pages describe the job as the place where estimates, proposals, and customer approval meet (for example [JobTread estimating](https://www.jobtread.com/features/estimating), seen 2026-10-12); only that general pattern is used, no screens or wording.

1. **Information architecture.** The contractor's work is the top level; system tools sit one level down. Main nav: New job · Today · Jobs · Schedule · Customers · Price book · Reports · Settings · Admin. On phones the bar keeps New job, Today, Jobs, Schedule, Customers, and More (the Admin hub, which lists everything else).
2. **The job is the hub.** One page per job with its steps in order (Measure, Estimate, Proposal, Schedule, Actual costs), each showing where it stands, and one primary next action. Supporting views (where the numbers come from, price history, field steps) sit under a "Details" group.
3. **One primary action per screen.** Primary is solid; everything else is a quiet or outline button.
4. **Contractor words.** Proposal (not client proposal), Actual costs (not actuals), Where the numbers come from (not lineage), Price history (not revisions), Customers (not users). Code names stay internal.
5. **The likely path first, the unusual path one step away** (progressive disclosure). Measuring by hand is first; the simulated scan is a clearly labeled preview.
6. **Honest states.** Never claim something false; simulated means simulated; a gap is named, never a zero (the existing rule stays).
7. **Forms:** labeled fields, one error message at the top in plain words, keep what was typed.
8. **States:** every list has an empty state with the next action; every save lands somewhere that shows the result.
9. **Responsive:** one column under 720px; tap targets at least 24px (AA) and 44px where practical.

## 4. Prioritized plan

| ID | Tier | Change | Why (finding) |
|---|---|---|---|
| UX-1 | P0 | By-hand measuring reaches the estimate: the form asks which measurement (Wall A length, Wall A height, or another note); Wall A entries use the keys the estimate already understands; the work item says "measured by hand" when it was | J4 dead end |
| UX-2 | P0 | Remove or correct the five false statements | incorrect information |
| UX-3 | P0 | Measure opens with "Enter measurements by hand" as the primary action; the scan preview is secondary and labeled simulated | likely path hidden behind "Simulate: no scan hardware" |
| UX-4 | P1 | Navigation: add Schedule, Customers, Reports; phones keep six items with More | J8 and J9 needed Admin; customers buried |
| UX-5 | P1 | Job page as hub: ordered steps with status, one primary next action, Details group, contractor words | 7 equal buttons, no order |
| UX-6 | P1 | Customer on the job page: name shown, link to give the customer portal access | two unconnected customer ideas |
| UX-7 | P1 | Admin hub split into "Your business" and "System" | daily work mixed with system tools |
| UX-8 | P2 | Small polish (spacing of the step strip, mobile bar) | presentation |

Escalations (not done; the owner decides): connecting the job's Customer field to a portal account automatically (data model); any change to pricing, rollup, tax, or the gap rules; merging or deploying.

## 5. Evidence trail (product finding to test)
| Product finding | Repository finding | Requirement | Implementation | Test |
|---|---|---|---|---|
| PF-1 A contractor measuring with a tape cannot get a priced estimate | `measure.apply` needs `wall_a.*`; manual keys are `manual.N` | REQ-1 Hand-entered Wall A length and height feed the estimate exactly like confirmed scan values, recorded as entered by hand | UX-1 | J4 audit; `tests/test_ux_contractor_flow.py` |
| PF-2 Screens state things that are not true | five template lines (§1) | REQ-2 No screen claims something false about storage, persistence, or simulation | UX-2 | template text tests |
| PF-3 The common path is hidden behind a simulation choice | `capability.html` order | REQ-3 Measuring by hand is reachable in one click from the start of Measure | UX-3 | J4 clicks |
| PF-4 Schedule, customers, and reports are hidden under Admin | `base.html` nav | REQ-4 Schedule, Customers, and Reports are one click from anywhere | UX-4 | J2, J8, J9 clicks |
| PF-5 The job page has no order or next step | `estimate.html:15-23` | REQ-5 The job page shows the steps in order with status and one primary next action | UX-5 | J6, J7 clicks; page test |
| PF-6 Customer name and portal account are unconnected | `Job.client_name` vs `owner_user_id` | REQ-6 The job page shows the customer and how to give them portal access | UX-6 | page test |
| PF-7 Admin mixes daily work with system tools | `admin/home.html` | REQ-7 Admin separates the business from the system | UX-7 | page test |

Results after implementation: see section 6 (added after the `after` audit).

## 6. Results (label `after`, same harness, same journeys, same isolated demo data)

| ID | Journey | Before: done / clicks / loads | After: done / clicks / loads | Change |
|---|---|---|---|---|
| J1 | Open the job needing attention | yes / 1 / 1 | yes / 1 / 1 | same |
| J2 | Add a customer | yes / 3 / 3 | yes / 2 / 2 | 1 fewer click and page (Customers in the nav) |
| J3 | Create a job | yes / 2 / 2 | yes / 2 / 2 | same; false "demo memory" claim gone |
| J4 | Measure Wall A by hand into the estimate | **no** (dead end after 6) | **yes / 5 / 1** | now possible |
| J5 | Open an estimate | yes / 2 / 2 | yes / 2 / 2 | same |
| J6 | See where the numbers come from | yes / 3 / 3 | yes / 3 / 3 | same (kept visible on purpose; an interim version hid it under Details and measured 4, so it was moved back) |
| J7 | Review the proposal | yes / 3 / 3 | yes / 3 / 3 | same clicks; now a numbered step with its status |
| J8 | See the schedule | yes / 2 / 2 | yes / 1 / 1 | 1 fewer (Schedule in the nav) |
| J9 | Actual costs, then reports | yes / 5 / 5 | desktop yes / 4 / 4; phone yes / 5 / 5 | 1 fewer on desktop; phones reach Reports through More |

Totals for the eight journeys that worked before (J1 to J3, J5 to J9), desktop: 21 clicks before, 18 after. The one that did not work (J4) now works in 5 clicks.

**Measured:** task completion, clicks, typed fields, page loads, and the automated page checks (desktop and phone width). **Not measured (GAP until the brother walkthrough):** whether a contractor understands the screens, finds the right step without help, or trusts the numbers. The click counts assume the user already knows where to go; the walkthrough is the real test.

**Accessibility (automated, narrow):** the after run found no unlabeled fields, unnamed controls, missing alt text, heading-count problems, or tap targets under 24px. Two findings along the way were fixed: the Details menu pushed the page sideways on phones (fixed: it opens in place under 720px), and the checker itself reported closed-menu links as unnamed (checker fixed). One intermittent finding remains: the customer detail page measured wider than the window once during load, then 1280px exactly on a settled page; not reproduced (GAP: investigate if it reappears).

**Tests:** full suite green after the changes: 454 passed, 2 live-network tests deselected by the project default (440 before the sprint plus 14 new), including `tests/test_ux_contractor_flow.py` and the headless owner tour, which now follows the new Measure path.

### Product finding to test (completed trail)
| Requirement | Implementation (commit) | Test result |
|---|---|---|
| REQ-1 hand-entered Wall A feeds the estimate | `449bf28` measure route, manual form, review checklist | 5 tests pass; J4 FAIL to OK (5 clicks) |
| REQ-2 no false claims | `449bf28` five texts corrected | 1 test passes |
| REQ-3 hand entry first | `449bf28` capability screen | 1 test passes; J4 path starts with it |
| REQ-4 Schedule, Customers, Reports in the nav | `381199b` base.html, active tabs | 2 tests pass; J2 3 to 2, J8 2 to 1, J9 5 to 4 (desktop) |
| REQ-5 job page steps and one next action | `381199b` progress.py, estimate.html; gap wording in the follow-up commit | 3 tests pass; J7 same clicks, steps visible |
| REQ-6 customer and portal access on the job | `381199b` estimate.html, Customers page | 1 test passes |
| REQ-7 Admin split | `381199b` admin/home.html | 1 test passes |
