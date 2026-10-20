# FINAL V1 Owner Acceptance (one document, one sequence)

Status: V1 software is COMPLETE and machine-accepted at the current
branch head. This is the ONE sequence that takes you from "returned to
the keyboard" to "ACCEPT V1 and decide the merge." Everything here is
yours alone; automation cannot do any of it for you and has not
pretended to.

V1 SCOPE (frozen): estimator and jobs, customer ownership, proposals,
scheduling/crews, two-way messages, actuals and analytics, price book
with history, supplier CSV, Price Intelligence foundation with the
provider validation harness, auth (signup, verification, recovery),
customer Account/Delete, production-readiness software, and the device
SERVER contract. Explicitly NOT in the V1 merge gate: live 1build or
Lowe's connections (post-V1, owner-gated), physical capture hardware
(owner-device acceptance, server contract is V1-sufficient), and
production deployment (owner credentials/decisions; gates launch, not
the merge).

## PART 1: Quick health check (2 minutes)

```
cd C:\Users\Admin\Projects\buildersim
.venv\Scripts\python -m flask --app webapp run
```
Open http://127.0.0.1:5000/healthz: expect status ok, database true,
migrations_current true, email_provider smtp. If email_provider says
outbox, you are talking to a stale or unconfigured process; stop and
check for stray servers.

## PART 2: Admin walkthrough (15-20 minutes)

Log in as admin and touch each surface once, reading the "What does
this mean?" disclosures as you go: the Today dashboard (action signals
appear only when real data backs them), a job end to end (measure with
the trust gate, estimate with named gaps, lineage, explicit Reprice
with revision 1 unchanged), the schedule (double-book once to see the
conflict NAMED), Price Book (history on an update), Price Intelligence
(record an observation with delivery EMPTY: "delivery unresolved" must
appear and no landed winner may be claimed; then Provider validation:
1build and Lowe's must say not configured), and Communications.

## PART 3: Customer walkthrough (10 minutes, disposable accounts)

Log out; Create account with a throwaway address; verify from the
email; log in; see the empty portal; exchange a message with yourself
(admin replies from the user page; the thread stays in order, labeled
You/Contractor); open Account, check Profile and Security; then Data &
Privacy: try a WRONG-password delete (refused), then delete for real.
Confirm the sign-out, the generic login refusal, the confirmation
email, and (as admin) the tombstoned account with your records intact.
If you decline the destructive delete test, the automated proof is
strong (12 pytest tests plus browser acceptance); tell me and I will
record: MANUAL DELETE DESTRUCTIVE TEST WAIVED BY OWNER. The feature is
tested either way; only the word "waived" needs your consent.

## PART 4: Real email checks (real inbox, 5 minutes)

Both flows are automated-green and the software side is done; only the
physical mailbox proof remains: (1) Forgot password for a test
account: real reset email arrives, new password works, old fails,
"password was changed" notice arrives. (2) Resend verification for an
unverified signup: the newest link works, the older is refused.

## PART 5: Database and training (at your pace)

Answer the open Lesson 2 teach-back (database-training.md, Resume Here
block), then run the read-only join and Lab 6 there. 22 tables now;
the tour of all of them is in the same document.

## PART 6: Headed owner tour (about 5 minutes, isolated demo data)

```
.venv\Scripts\python scripts\owner_tour.py --pause
```
17 sections; section 7 now includes Price Intelligence and the
validation harness; sections 16-17 cover signup, messaging, and
Account/Delete. Nothing it does touches your real data.

## PART 7: Hardware (NOT a V1 blocker)

Policy: the server-side device contract (credentials, ingestion API,
fixtures, tests) is V1-complete; PHYSICAL device acceptance
(docs/owner/hardware-acceptance-checklists.md) is an owner-device gate
for the capture feature itself, after merge, when you have hardware in
hand.

## PART 8: Production decisions (gate LAUNCH, not the merge)

Hosting, domain, HTTPS, production SMTP and BASE_URL: activation
checklist in production-deployment.md, all OWNER CREDENTIAL/DECISION.
1build/Lowe's: runbook and sample plan are ready
(1build-onboarding.md, material-provider-validation-sample.md);
deliberately outside the merge gate unless you choose otherwise.

## PART 9: Final declaration (only you)

When Parts 1-6 are done (Part 3 delete step done or explicitly
waived, Part 4 both inboxes confirmed), say the words:

  "I ACCEPT V1."          (final human V1 acceptance)
  "MERGE IT." / "HOLD."   (the merge decision, separately)

Nothing merges, deploys, or gets called accepted until you say so.
