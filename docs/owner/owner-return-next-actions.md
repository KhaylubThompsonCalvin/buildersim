# Owner Return: Where We Are and What To Do Next (updated 2026-09-03, pre-merge)

WHERE ARE WE? **V1 software is complete. All safe machine acceptance
is green (427 tests, browser acceptance, 17-section tour, security and
persistence passes). What remains is your manual acceptance and the
merge decision.** The ONE document to follow now is
docs/owner/final-v1-owner-acceptance.md: nine parts, from a 2-minute
health check to the final declaration. Priority order: Part 1 health
check (shortest, highest value), Part 4 real-email inbox checks (5
minutes, completes the email story), Part 2 admin walkthrough, Part 3
customer walkthrough (delete step waivable on your explicit word),
Part 6 headed tour, Part 5 training, then Part 9: "I ACCEPT V1" and
the merge call. Hardware and production credentials gate later
launch steps, not the merge. Everything below is the earlier detail,
kept for reference.

## 1. Where are we?

Software-side V1 is complete and freshly machine-accepted end to end.
Branch feat/v1-completion-runway (NOT merged; that decision is yours),
365 tests green, all Playwright acceptance green, migration current.
Real transactional email works and you have already proven the test
message and a real signup verification in Gmail. What stands between
here and the merge is YOUR acceptance, not code.

## 2. What automation completed while you were away

- Owner tour grew section 17: the customer Account area and a full
  self-service deletion demonstration on disposable tour data.
- Browser acceptance extended: signup acceptance now walks the Account
  area and deletion (54 checks); everything re-run green, including a
  fresh 30-check full-product acceptance
  (docs/acceptance/2026-09-02-v1-automated-acceptance.md).
- New owner materials: hardware acceptance checklists
  (hardware-acceptance-checklists.md), customer portal gap analysis
  (customer-portal-gap-analysis.md), a production activation checklist
  (in production-deployment.md), a post-V1 data backlog, and a
  training Resume Here block in database-training.md.
- Docs refreshed to current truth (email status, counts, tour list).

## 3. What changed in the product

One stakeholder-requested feature landed after the checkpoint:
TWO-WAY MESSAGING. Customers can now reply (general and job-scoped),
with server-side attribution, Customer/Contractor labels on both
sides, and full retention through restart and account deletion. See
docs/owner/customer-messaging.md. After that, two more phases landed
on 2026-09-03: the Price Intelligence foundation
(docs/owner/price-intelligence.md) and the admin journey + material
credibility pass (docs/owner/admin-dashboard-guide.md and
material-source-credibility.md): an action dashboard with real-data
signals, plain-language contextual help across hard concepts,
identity metadata + cautious human-confirmed matching for
observations, and deterministic "Why this price?" evidence. 413 tests
total, all browser acceptance green, migrations through efe240d24d43
(21 tables). A further phase (2026-09-03, later session) added the
provider validation harness: the safe path to the first real external
price provider, with raw evidence, honest failure states, disagreement
explanations, and a complete 1build onboarding runbook
(docs/owner/1build-onboarding.md) plus a 9-material controlled sample
plan. 427 tests, migration 10deb2c5bab1, 22 tables.

## 4. What did NOT change

The engine, auth rules (schema gained ONE new table on 2026-09-03:
material_price_observations for Price Intelligence, migration
082ce88af0bc, applied automatically on next start with a pre-migration
backup), email
behavior, your .env, DNS, credentials, governance wording, and the
unmerged status of the branch.

## 5. What still requires you personally

Account/Delete manual acceptance; real-mailbox Forgot password and
resend checks; the training continuation and headed tour; the full
acceptance checklist (v1-owner-acceptance.md); hardware; production
credentials/hosting; the 1build decision; final human V1 acceptance;
the merge itself.

## 6. The exact first thing to do

Manually accept the customer Account and Delete flow with a DISPOSABLE
test account, and while that account exists, run the 7-step messaging
acceptance in docs/owner/customer-messaging.md. After that, walk the
6-step Price Intelligence acceptance in
docs/owner/price-intelligence.md (admin-only, no credentials needed).

## 7. Exact commands

```
cd C:\Users\Admin\Projects\buildersim
.venv\Scripts\python -m flask --app webapp run
```

Then in the browser: http://127.0.0.1:5000/healthz (expect
email_provider smtp), then follow the eight steps in
docs/owner/customer-account-area.md ("Verify it yourself"): sign up a
throwaway address you control, verify from your real inbox, open
Account, try a wrong-password delete, then a real delete.

## 8. What you should expect to see

The three-tab portal (My jobs, Messages, Account); your test email in
Profile; "That password is not correct" on the wrong-password attempt;
"Account deleted" and a sign-out on success; a generic login refusal
afterward; the deletion confirmation email in your real inbox; and in
Admin, a disabled account with a deleted-... address while any jobs
and messages for it remain.

## 9. What NOT to do

Do not delete your admin or any real customer account; do not paste
credentials anywhere; do not merge yet; do not run the acceptance
scripts against your development database (they bootstrap their own
isolated data); do not trust a server whose /healthz you have not
checked.

## 10. Required before merge

Your completed acceptance checklist (v1-owner-acceptance.md, now 21
steps), the remaining real-mailbox email checks, the headed tour, and
your explicit merge authorization. Hardware and hosting can follow the
merge; they gate launch, not the merge itself.
