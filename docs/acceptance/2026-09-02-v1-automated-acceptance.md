# CURRENT V1 AUTOMATED ACCEPTANCE COMPLETE (2026-09-02)

Machine acceptance of software-side V1 as it exists NOW, including
every feature added after the 2026-09-01 pre-acceptance (account
recovery, transactional email, provider-incident safeguards, customer
Account area with self-service deletion). This is NOT final human
acceptance; that remains the owner's alone.

Branch feat/v1-completion-runway; feature code through `520d666`.

## What ran on 2026-09-02, all green

1. Full pytest: **365 passed, 0 failures**, 2 network tests deselected
   by design.
2. Assembly validation: 13 assemblies valid.
3. Owner tour self-check: all **17** sections headless (now including
   self-signup and the Account/Delete demonstration) inside the suite.
4. `scripts/v1_acceptance.py` (fresh isolated database, outbox-pinned
   server): **30/30 PASS** across the full product: invites,
   measurements to estimate, lineage, Reprice, proposal privacy,
   scheduling with named conflicts, actuals, device credential flow
   with contract ingestion and revocation, CSV import, analytics, the
   customer security matrix, 18 surfaces x 5 viewports with zero
   overflow, labels/focus, zero console errors/5xx/failed assets.
5. `scripts/signup_acceptance.py`: **54/54 PASS**, extended today with
   the Account area: nav presence and active state, own-profile-only,
   Security routing to the reset flow, Danger Zone, wrong-password
   refusal, successful deletion with neutral sign-out, generic login
   refusal afterward, admin view of the tombstoned account with the
   real address gone, plus the original signup/verification/role
   injection/denial/responsive matrix.
6. `scripts/auth_acceptance.py`: **75/75 PASS** (three-path login,
   end-user and admin recovery, live cross-context session
   invalidation, enumeration equivalence, resend with newest-link
   wins, replay/CSRF/redirect abuse, responsive auth forms).
7. Restart persistence: covered in the suite
   (test_db_foundation::test_data_survives_application_restart and the
   measurement-provider restart linkage test), plus the historical
   8/8 live restart pass recorded in the 2026-09-01 evidence.
8. Migration current = head = 7f049272cc40; schema drift test green;
   20 tables.
9. Security/architecture static pass: no eval anywhere (whitelist AST
   only), Argon2id only, digest-only token and device-secret storage,
   no password printing, TESTING pinned to outbox, demo harnesses
   pinned to outbox, U+2014 count 0.

No real email was sent, no hardware touched, nothing deployed, and no
owner-only item was marked complete.
