# Owner Acceptance Tour: Watch Manors.ai Work

Status: READY FOR OWNER.

## The one command

From the repository root, in a normal terminal:

```
.venv\Scripts\python scripts\owner_tour.py
```

A visible browser opens and walks through the whole product, slowly,
while the terminal narrates what you are watching and why it matters.
About 3 to 5 minutes at the default pace.

Options:

```
--pause          stop after each section until you press Enter
--section 9      run just one section (1 through 17)
--slow-mo 900    slow the browser actions further (milliseconds)
--headless       no visible browser (this is what the test suite runs)
```

## The 17 sections

1. Admin login and the application shell
2. Database administration (migration current vs head, tables, browsing)
3. Users: invite, dev outbox, verification link, activation, disable/reactivate
4. Create a job and assign the customer
5. Measurements: manual, simulated scan, provenance, low-confidence
   correction, confirmation, capture sessions
6. The estimate: takeoff, roll-up, gaps, quality, lineage
7. Price Book: add, update, history lineage, confidence and staleness
8. Settings: change, persist, and why sealed history never moves
9. Reprice: explicit action, visible delta, revision 1 unchanged
10. Proposal privacy: internal vs client document
11. Actuals: record and compare, named gaps
12. Analytics: definitions and honest UNAVAILABLE states
13. End-user portal and the security walls (live 403 demonstration)
14. Backups and migrations, safely
15. Scheduling and crews (plan, start, complete, week view)
16. Self-service signup and two-way messaging: a customer creates
    their own account, verifies by email, sees an empty portal, stays
    locked out of every internal surface, then messages you and gets
    your reply in one ordered conversation
17. Customer Account area and self-service deletion: Profile, Security,
    Data & Privacy, the Danger Zone delete with wrong-password refusal,
    and proof the contractor's records survive

## Three different things, never confused

- **Automated acceptance tests** (`.venv\Scripts\python -m pytest`): the
  real proofs, hundreds of them, run headless in seconds. They gate every
  change.
- **The headed Owner Tour** (this document): a watchable demonstration
  built ON the same machinery, for a human. It asserts what it shows, and
  the suite runs it headless so the demo can never silently rot.
- **Production data**: does not exist yet. The tour uses its own isolated
  database at `instance/owner_tour/tour.sqlite`, freshly reset every run,
  clearly labeled demo data. Your development database
  (`instance/buildersim.sqlite`) is never touched by the tour.

The tour admin password is random per run and printed in the terminal;
nothing is stored.

## What each demonstration actually proves (test map)

The full mapping lives in `docs/owner/owner-tour-test-map.md`. Highlights:

| You watch | The real proof lives in |
|---|---|
| Old revision unchanged after Reprice | `tests/test_estimating_persistence.py::test_reopening_reproduces_the_original_total_exactly` and `::test_reprice_appends_a_revision_and_preserves_the_parent` |
| End user cannot open another user's job | `tests/test_portal_authz.py::test_end_user_cannot_reach_another_users_job` |
| Proposal never leaks margin/overhead | `tests/test_webapp.py::test_proposal_serializer_key_allowlist_is_exact`, `::test_rendered_proposal_leaks_no_internal_figures`, `tests/test_portal_authz.py::test_portal_proposal_leaks_no_internal_economics` |
| Unknown price is a gap, never zero | `tests/test_rollup.py::test_seed_line_does_not_change_the_total`, `tests/test_webapp.py::test_unsourced_lines_stay_excluded_through_persistence` |
| Opening pages never reprices | `tests/test_estimating_persistence.py::test_reprice_via_http_is_post_only_and_get_never_reprices`, `tests/test_webapp.py::test_get_routes_never_mutate_measurements` |
| Unverified measurements never reach the engine | `tests/test_webapp.py::test_apply_refuses_unconfirmed_measurements` |
| Rescan preserves human-verified values | `tests/test_webapp.py::test_rescan_preserves_human_verified_measurements` |
