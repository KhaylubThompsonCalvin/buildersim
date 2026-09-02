# Customer Portal Gap Analysis (2026-09-02)

Evidence-based classification of possible customer-portal features
against the code as it exists on feat/v1-completion-runway. Verified by
reading webapp/routes/portal.py, the portal templates, and the portal
test suites; nothing below is inferred from labels.

## What exists today (verified)

My jobs (own jobs only, useful empty state); job page with the
client-safe proposal or an honest still-being-prepared state plus
job-scoped messages; Messages (real persisted admin-to-customer mail);
Account with Profile, Security (password via the one reset flow), and
Data & Privacy with the Danger Zone delete. Authorization walls and
the deletion/retention model are covered by 365 automated tests.

## Classification

**A. Required for current V1 acceptance: NONE OPEN.** No broken or
misleading customer UI was found; every navigation label leads to a
real, working surface, every empty state is honest, and nothing
internal leaks. V1 customer scope is complete as designed.

**B. Nice-to-have after V1** (real value, not blocking):

- Job status timeline / progress view (status exists as a badge; no
  history timeline is stored for display yet).
- Next scheduled visit on the customer job page (schedule_blocks data
  exists server-side; deliberately not exposed to customers yet, and
  exposing it needs a product decision about what customers should
  see).
- Customer-to-contractor message sending (receiving works; sending
  would need spam/abuse thought and an admin inbox).
- Authenticated in-app password change (current reset-by-email path is
  safe and sufficient; in-app change is a convenience).
- Customer data export (their proposal is already viewable; a
  download/export is a convenience with privacy design questions).

**C. Future product work:**

- Documents (contracts, photos, permits) on the customer job page: no
  storage model exists for customer-visible documents.
- Customer-visible measurement views: measurements are contractor
  working data; exposing them raises presentation and liability
  questions worth a real product decision.
- Payments, approvals/e-signature on proposals, notifications beyond
  email.

## Recommendation

Ship V1 with the portal as is. Revisit B items only after the owner
has lived with real customers; every one of them is additive and none
changes the data model destructively.
