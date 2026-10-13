# Contractor walkthrough regression checklist

Run before every walkthrough or demo, and before any merge of UX work. Automated items run with `.venv\Scripts\python -m pytest` and `.venv\Scripts\python scripts\ux_audit.py --label check`; manual items take about 10 minutes on the walkthrough server (`scripts\walkthrough_server.py`).

## Automated
- [ ] Full test suite green (includes `tests/test_ux_contractor_flow.py` and the headless owner tour).
- [ ] UX audit: all nine journeys complete on desktop and mobile; clicks not higher than the last recorded run (docs/ux/2026-10-12-contractor-ux-audit.md section 6).
- [ ] UX audit accessibility findings: none new.

## Manual (desktop, then a phone-width window about 390px)
- [ ] The dark ribbon says demo data on every page.
- [ ] Today: "+ New job", Jobs, Schedule, Customers visible in the bar; on a phone, More opens Admin, which lists Price book, Reports, and Settings.
- [ ] New job: no claim that data disappears on restart; creating a job lands on Measure.
- [ ] Measure: "Enter measurements by hand" is the first, primary button.
- [ ] Entering Wall A length 12 ft and height 8 ft shows both "ready"; "Add confirmed to estimate" is enabled only then; the job shows "Wall A (measured by hand)".
- [ ] Entering Wall A in inches is refused with the feet message; nothing is saved.
- [ ] Job page: five steps in order with plain status words; exactly one blue "Next:" button; Details opens Where the numbers come from, Price history, Field steps.
- [ ] Customer line shows the customer name and the portal-access link (or the portal email).
- [ ] Proposal opens (or explains in plain words what it still needs); no internal margin or overhead appears on it.
- [ ] Gaps still show as named gaps, never as $0.00; COST ONLY still blocks a price.
- [ ] Schedule tab highlights on the week view and the crews page; Customers on the customers pages; Reports on analytics.
- [ ] No horizontal page scroll on a phone except inside the estimate tables.
