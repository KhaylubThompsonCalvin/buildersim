# Tier 1 estimating (2026-10-12): status, any assembly, measurement sources, customer approval

Branch `feat/tier1-estimating`, from `ux/contractor-flow` at `843e266` (the walkthrough branch is untouched). Source of the requirements: the owner's vault study "Product Study - Contractor Software Benchmark (2026-10-12)", section P4 (R1 to R4); public evidence from three contractor products, translated into original requirements. Implemented by Claude on the owner's instruction "Please start implementation" (AI-completed work; Learning Debt below).

## Requirements and how each is met
| ID | Requirement | Implementation | Tests (`tests/test_tier1_estimating.py`) |
|---|---|---|---|
| R4 | The contractor can see and change a job's status (draft, bid sent, won, lost, complete) | `DbStore.set_status`, `POST /jobs/<slug>/status`, a status control on the job page; the Jobs filter lists every status | 4 |
| R1 | The contractor can add any of the 13 assemblies to a job, enter its sizes, and see priced lines with sources | `webapp/routes/items.py`: choose (`/jobs/<slug>/work/new`) and form (`/new/<assembly>`); pricing through `add_work_item` (the normal add-and-reprice path); "+ Add work" on the job page | 5 |
| R2 | A confirmed measurement can fill any input of the same unit; every input records where it came from | the form offers confirmed measurements in the input's unit; typed sizes with a measurement unit are saved as confirmed hand measurements; `work_items.input_sources_json`; the sources page shows "Sizes used by each work item" | 3 |
| R3 | The customer approves the proposal in the portal with a typed signature; the approval records who, when, which price version, and the total seen; the job becomes Won | `webapp/services/approvals.py`, `POST /portal/jobs/<slug>/approve`, `proposal_approvals` table; the job page shows "approved by ..." or "version N approved; changed since"; the customer's approval is also sent as a message | 7 |

## Data change (migration `3a9e1c7d5b20`, additive and reversible)
- `work_items.input_sources_json` (nullable text): `{input_key: {"measurement": key} | {"entered": true} | {"chosen": true} | {"default": true}}`. Never read by the pricing engine. Rows made before this change show "not recorded".
- `proposal_approvals` (new table): job, price version number, total shown, signer user, typed name, approval time. Append-only. No IP address or device data is stored.
- The downgrade removes exactly these two; the existing drift and up-and-down migration tests cover it.

## Deliberate limits
- **No unit conversion:** a measurement fills only an input in the same unit (inches never silently become feet).
- **Sizes are copied when the work is added:** editing a measurement later does not change an existing work item. A "refresh from measurements" action is Tier 2.
- **No delete or edit of a work item yet** (Tier 2; revisions stay sealed either way).
- **The typed-name signature is not legal advice:** whether it is binding where the owner works is for the owner to confirm. Decline or "request changes" is done with the existing job messages.
- **Pricing is unchanged:** no change to the rollup, tax, margin, gaps, or the labor wage source (R7, the stored wage file in every mode, remains an owner decision).

## Learning Debt (AI-completed; not evidence of the owner's independent skill)
| ID | What Claude built | Repay by |
|---|---|---|
| LD-T1-1 | `set_status` and its route | add a "Lost reason" field from a one-page spec, tests first |
| LD-T1-2 | `routes/items.py` (form validation, sources) | trace one POST from form to `add_work_item` with hints; then add the Tier 2 "remove work item" yourself |
| LD-T1-3 | `input_sources_json` and the sources table | explain why sources live beside the inputs and never in the engine |
| LD-T1-4 | `services/approvals.py` and the portal approval | rebuild "request changes" as a second customer action from its tests |
| LD-T1-5 | the migration | write the downgrade for a one-column change yourself and run the drift test |
