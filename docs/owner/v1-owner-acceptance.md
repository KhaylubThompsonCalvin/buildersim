# Manors.ai v1 Owner Acceptance

> SUPERSEDED as the acceptance sequence by
> [final-v1-owner-acceptance.md](final-v1-owner-acceptance.md), the
> single consolidated pre-merge package. This document remains a valid
> detailed walkthrough reference.

Status: READY FOR OWNER. Every software-only v1 phase is built and
machine-accepted (379 automated tests; Playwright acceptance: 30-check
full product, 8-check restart pass, 60-check signup/account/messaging,
75-check authentication; five viewports). What remains is
YOU: the human acceptance below, plus the two categories nothing can
substitute for (your devices, your credentials).

Work through this in order when you return. Steps 1 to 7 are setup and
safety; 8 onward is the product walkthrough. Check items off as you go.

1. **Start the app**: `.venv\Scripts\python -m flask --app webapp run`
   then open http://127.0.0.1:5000. (Production serving uses
   `flask serve`; see docs/owner/production-deployment.md.)
2. **Create or reset your admin**:
   `.venv\Scripts\python -m flask --app webapp admin-create` (or
   `admin-reset-password`). Real terminal window; hidden prompts.
3. **Open the database**: run through
   docs/owner/database-training.md Labs 1 to 6 (locate, db-status,
   /admin/database, sqlite3, SELECTs, follow a job across tables).
4. **Watch the Owner Tour**:
   `.venv\Scripts\python scripts\owner_tour.py --pause`
   All 17 sections, at your pace, against isolated demo data.
5. **Run the automated tests yourself**:
   `.venv\Scripts\python -m pytest` (expect 379 passed) and
   `.venv\Scripts\python -m cli.validate_packs` (13 assemblies). The
   test-to-demo map (docs/owner/owner-tour-test-map.md) tells you what
   each protection is called and where it lives.
6. **Inspect a test report**: run
   `.venv\Scripts\python -m pytest -v tests/test_estimating_persistence.py`
   and read the test names as sentences; they are the product's promises.
7. **Create a backup and verify it**:
   `.venv\Scripts\python -m flask --app webapp db-backup`, then confirm
   the file in `instance\Backups\`.
8. **Create a test customer**: Admin, Users, invite an address you
   control; open the link from the dev outbox; set a password.
9. **Create an account the customer way**: log out, click Create
   account on the login page, sign up with a second test address, find
   the verification link in the dev outbox, verify, log in, and see the
   empty portal. Confirm the new account cannot open /admin. (Exact
   flow: docs/owner/owner-tour-test-map.md, signup rows; the tour
   demonstrates it in section 16.)
10. **Create a job** and assign it to a customer.
11. **Measure**: manual entry, the simulated scan, and a JSON import;
    watch everything land unverified; confirm and correct.
12. **Estimate**: read the roll-up, the gaps, and the quality score.
13. **Reprice**: change a price, Reprice, read the delta, and reopen the
    first revision to see it unchanged.
14. **Inspect lineage**: every number's source, date, confidence, rule.
15. **Send the proposal message**: from the user page, send "Proposal
    available"; view the proposal as the customer; confirm no internal
    economics appear anywhere. Then have the customer REPLY from their
    Messages tab and confirm you see it labeled Customer (full steps:
    docs/owner/customer-messaging.md).
16. **Record an actual** (labor hours for the SOC you estimated) and
    read the estimate-vs-actual panel and its named gaps.
17. **Inspect analytics**: find one UNAVAILABLE metric and say why zero
    would be wrong.
18. **Schedule crew**: add a crew member, plan a block, double-book to
    see the named conflict, start and complete it, and note that hours
    still only exist when you record them.
19. **Verify end-user permissions yourself**: as the customer, try
    /admin, another job's URL, and the price book; watch the denials.
    Then accept the Account area and Delete account flow with a
    DISPOSABLE test account (exact steps:
    docs/owner/customer-account-area.md; the tour demonstrates it in
    section 17).
20. **What remains OWNER DEVICE REQUIRED**: real capture (RoomPlan on a
    LiDAR iPhone, ARCore, Bluetooth laser, RGB depth). The device API,
    credentials, and contract are live and tested; a native client needs
    your hardware and toolchains
    (docs/superpowers/specs/2026-09-01-measurement-hardware-research.md).
21. **What remains OWNER CREDENTIAL REQUIRED**: going live (host, domain,
    HTTPS, production SMTP/BASE_URL); prepared in
    docs/owner/production-deployment.md. Real LOCAL email is already
    owner-verified for the test message and signup verification;
    still pending in a real mailbox: Forgot password and resend
    verification (docs/owner/email-setup.md). Also OWNER DECISION
    REQUIRED: whether to trial 1build for live material pricing
    (docs/superpowers/specs/2026-09-01-material-price-intelligence.md).

When all boxes are checked, v1 human acceptance is yours to declare.
