# V1 Pre-Merge Evidence (2026-09-03)

AUTOMATED ACCEPTANCE COMPLETE. FINAL HUMAN ACCEPTANCE PENDING.
This is machine evidence at the pre-merge head of
feat/v1-completion-runway; it is NOT a production approval and does
not substitute for the owner's declaration in
docs/owner/final-v1-owner-acceptance.md.

Everything below was run fresh on 2026-09-03 and is reproducible with
the named commands. No live network, no real email, no real provider
credentials, no hardware claims.

1. Full pytest: **427 passed, 0 failures**, 2 network tests deselected
   by design (`python -m pytest`).
2. Browser acceptance, isolated outbox-pinned environments:
   - v1 full product: **35/35** (`scripts/v1_acceptance.py`), now with
     a **22-surface x 5-viewport** zero-overflow sweep covering the
     dashboard, jobs, estimate/lineage/revisions/proposal, schedule,
     admin suite, price book, Price Intelligence index/detail, the
     provider validation harness, and communications.
   - signup/account/messaging: **60/60** (`scripts/signup_acceptance.py`).
   - authentication/recovery: **75/75** (`scripts/auth_acceptance.py`).
3. Owner tour headless self-check: **17/17 sections** inside the suite;
   section 7 now demonstrates Price Intelligence and the validation
   harness; the headed human run remains OWNER PENDING.
4. Migration: current = head = `10deb2c5bab1`; 22 tables; fresh
   base-to-head, populated stepwise upgrade, full downgrade/upgrade
   cycle, and model/migration drift tests all green in the suite.
5. Assemblies: 13 valid (`python -m cli.validate_packs`).
6. Security: focused auth/authz/device/provider/architecture suites
   green; static checks: no eval (whitelist AST only), Argon2id only,
   digest-only tokens and device secrets, raw provider evidence
   allowlist-sanitized with SHA-256 fingerprints, TESTING and every
   demo harness pinned to the outbox, external providers honestly NOT
   CONFIGURED and refusing without credentials.
7. Secret scan: clean (no key-shaped strings anywhere tracked; .env
   untouched and gitignored).
8. U+2014 scan: 0 files.
9. Persistence: restart, sealed-revision immutability, price/history,
   messaging, account-tombstone, and provider-evidence persistence all
   covered by green tests.
10. Data integrity: append-only history/actuals/events preserved; the
    tombstone design retains contractor records (verified by tests);
    no cascade destroys business data.

V1 scope at this head is frozen as stated in
docs/owner/final-v1-owner-acceptance.md; live 1build/Lowe's, physical
hardware, and deployment are explicitly outside the merge gate.
