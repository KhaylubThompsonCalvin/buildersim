# UX sprint handoff (2026-10-12): branch `ux/contractor-flow`

**Status:** complete on an isolated branch; **not merged, not pushed, not deployed.** Base: `971762b` (`feat/design-refresh-walkthrough`, which already contains the unmerged V1 work). The V1 acceptance and merge decision and the Manors.ai freeze are unchanged and remain the owner's.

## What changed (and what did not)
- **Changed:** measure templates and the hand-entry route (`webapp/routes/measure.py`), one optional argument on `DbStore.add_manual_measurement`, a read-only progress summary (`webapp/services/progress.py`), navigation and page wording, the admin hub, CSS for the step strip and phone navigation, tests, the owner tour's measure step, and new scripts and docs.
- **Not changed:** pricing, rollup, tax, overhead, margin, the gap and provenance rules, the measurement trust rule (human-verified values are never overwritten), authentication, permissions, the database schema, and migrations. No paid services. No real customer or production data touched (every run used the isolated tour database with email to the outbox).

## How to see it
- Click-count audit: `.venv\Scripts\python scripts\ux_audit.py --label check` (results in `instance/ux_audit/check/`).
- Hands-on: `.venv\Scripts\python scripts\walkthrough_server.py`, then follow `docs/owner/contractor-walkthrough.md`.
- Evidence and decisions: `docs/ux/2026-10-12-contractor-ux-audit.md` (audit, baseline, framework, plan, results, trail).

## Engineering notes for the next person
- **Hand entry and the estimate:** `measure.apply` builds the Wall A work item from `wall_a.length` and `wall_a.height` only. Hand entry now offers those two keys (feet only; inches are refused rather than converted, so no new arithmetic was added). Other hand entries stay `manual.N` notes. The next natural step is a general "measure to work item" mapping per assembly; that is a design decision for the owner (it touches what the estimate means).
- **Work item names:** "Wall A (scanned)" when any source is simulated, "Wall A (measured by hand)" when both are manual, "Wall A (measured)" otherwise (for example an import).
- **Progress summary:** counts existing rows and asks `client_proposal` whether a proposal can be shown. The Proposal step names open gaps ("preview ready; 1 number still needs a source first") instead of saying ready.
- **Phone navigation:** `.rail-only` items (Price book, Reports, Settings) are hidden under 900px; "More" opens the Admin hub, which lists them.

## Known limitations and open issues
1. The brother walkthrough has not happened: understanding and trust are unmeasured (GAP).
2. The customer name on a job and the customer's portal account are still two separate things; connecting them is a data-model decision (escalated, not done).
3. Estimate tables scroll sideways on phones (inside their box; the page no longer does).
4. One intermittent overflow reading on the customer detail page during load, not reproduced on a settled page.
5. Heading levels on the Admin hub use h2 for both sections and cards (cosmetic; P2).

## Learning Debt (AI-completed work; not evidence of the owner's independent skill)
Everything on this branch was designed and implemented by Claude under the owner's written Production Mode authorization. Proposed rows for the owner's vault (repaid by a guided explanation, then a rebuild):

| ID | What Claude built | What the owner cannot yet explain (until repaid) | Repay by |
|---|---|---|---|
| LD-UX-1 | the hand-entry fix in `measure.py` (keys, feet rule, never-overwrite message) | how a measurement key flows from the form to `apply` to a work item | trace the flow with hints, then re-add a third key (for example Wall B) from a one-page spec |
| LD-UX-2 | `progress.py` (read-only counts, proposal check, next action) | why counting rows is safe and how the next action is chosen | rebuild the next-action rule from its test, without the source |
| LD-UX-3 | the navigation and phone-only CSS | how `.rail-only` and the media queries decide what shows | change one tab's placement and predict the phone result first |
| LD-UX-4 | the audit harness (`ux_audit.py`, `journeys.py`) | how the journeys count clicks and why selectors must avoid the logout form | write one new journey (for example "record an actual cost") |
| LD-UX-5 | the tests in `tests/test_ux_contractor_flow.py` | how a test pins a requirement | write the test for the next requirement before its code |

## Approval checklist before any merge or deploy (owner)
- [ ] Watch the walkthrough with the contractor; record the feedback (docs/owner/contractor-walkthrough.md).
- [ ] Decide which findings change the plan.
- [ ] Review the diff `git diff 971762b..ux/contractor-flow` (or the commit list) and the audit doc.
- [ ] Decide the order: this branch sits on top of the unmerged V1 work, so merging it also brings V1 in. The V1 acceptance decision comes first.
- [ ] Decide on the escalations: customer name to portal account link; general measurement to work item mapping.
- [ ] Only then: merge, push, and any deployment, each as a separate yes.
