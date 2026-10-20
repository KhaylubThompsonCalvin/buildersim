# Manors Bid demonstration: a guided 15-minute run you can do yourself

Branch `demo/manors-bid-2026-10-14` (from `feat/market-index-preliminary`, which already contains every earlier
branch). Worktree `C:\Users\Admin\Projects\_worktrees\manors-bid-demo`. Nothing is merged, pushed, or deployed;
your checkout (`C:\Users\Admin\Projects\buildersim`) and its development database are never touched.

Everything in this demo is fictional or a sample: the business (Cedar & Pine Remodeling), the customers, the
supplier ("Golden"), and the carpenter wage (a stored sample file). The market index is real BLS data read from
FRED, and its last four months are preliminary. **Never use a number from this demo in a real bid.**

## 1. Launch (1 minute)
In PowerShell:
```powershell
cd C:\Users\Admin\Projects\_worktrees\manors-bid-demo
C:\Users\Admin\Projects\buildersim\.venv\Scripts\python.exe scripts\manors_demo.py
```
It builds a fresh demo database, loads the market index, and prints the address, the email, and a password for
this run only. Open **http://127.0.0.1:5300/**, go to **Log in**, and use what it printed
(email `owner-tour@manors.local`). Press Ctrl+C in that window to stop. Running it again starts over from scratch.

## 2. Enter a job (3 minutes)
1. **+ New job.** Name `Bathroom remodel - Rivera (fictional)`, customer `Rivera`, ZIP `97202`. Press **Create & measure the space**.
2. **Enter measurements by hand.** Wall A length `12` ft, **Add measurement**; then **Add by hand**, Wall A height `8` ft. Both show "confirmed, entered by hand".
3. **Back to estimate**, then **+ Add work**, then **Interior wall - wood stud**. Name it `Bathroom partition wall (Wall A)`. Under "or use a confirmed measurement", pick **Wall A - length: 12 ft** and **Wall A - height: 8 ft**. Press **Add to the estimate**.

## 3. Read the estimate (3 minutes)
- The price strip at the top says **4 of 4 numbers sourced**.
- Each line (studs, plates, nails, carpenter hours) shows **confirmed** and a black **SAMPLE** tag.
- The right panel is **internal, never shown to the client**: materials, burdened labor, overhead, contingency, break-even, price, and margin. In the demo it comes to **$693.59**.
- The tan **Market context** note shows how far the construction-materials index moved since the oldest quote. It names **May 2026 to Aug 2026 as preliminary** (BLS revises PPI values for up to 4 months) and credits FRED and BLS. It never changes a price.

## 4. Understand the pricing sources (3 minutes)
Press **Where the numbers come from**:
- **Every line's source and date:** `book:Golden` (the fictional supplier, quoted 2026-08-01) and the carpenter wage `bls:oews:47-2031` (from the stored sample file).
- **Market since quote:** each material line shows "0.0% since Aug 2026, preliminary".
- **Sizes used by each work item:** where 12 ft and 8 ft came from (your hand measurements) and that 16 in spacing was chosen on the form.
- **Measurements:** method, confidence, and capture time.

## 5. Review the customer proposal (2 minutes)
Press **Next: review the proposal**. This is what the customer would see:
- **Header:** the business name and the proposal number.
- **Labels:** a SAMPLE box, plus the demo terms that say it is not an offer.
- **Content:** the scope (item, work, dimensions) and the price, tax, and total.

Cost, burden, overhead, and margin are **not in this document at all**, rather than hidden. Oregon has no general sales tax, so tax is $0.00 here.

## 6. Optional (3 minutes)
- **Price book:** sample rows from "Golden" with dates and confidence. **Market index:** 956 observations, preliminary months, and the provenance of the file.
- **Customers:** invite `rivera@example.test` as "Customer (portal access)" and assign the job. In this demo the invitation stays in the dev outbox (Admin, System, Dev email outbox) and is never sent.
- **Schedule:** put the work on next week; **Reports**: how the jobs stand.

## Known limitations (say them before a contractor tries it)
- **Sample prices and wages:** all prices and the carpenter wage are samples. Labor is always priced from the stored sample wage file unless you enter your own rate under Settings (a known defect for real use).
- **Preliminary index:** market data is real BLS data, but its latest four months are preliminary and the file is from 2026-10-14.
- **Hand measurements:** they feed priced work through the work form; the room scan is a simulated preview, and the phone and tablet scanning apps have not been tested on real devices.
- **Missing estimate features:** there are no job-specific assumptions, exclusions, allowances, or change orders yet (proposed in research run manors-20261014-18ff69, not built).
- **Empty-job wording:** an empty job's step strip says "Proposal: ready to review", and its data-quality line says "Every figure above traces to a source" when there are no figures. Both are wording issues to fix.
- **Not production-ready:** this is a local demo server. It has not been deployed, and email is never sent.
