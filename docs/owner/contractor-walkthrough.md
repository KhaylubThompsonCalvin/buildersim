# Contractor walkthrough (hands-on, first real user test)

For: a contractor trying BuilderSim for the first time, with the owner watching and **not explaining**. Goal: learn where the product is clear and where it is confusing. Everything here is **DEMO DATA**; no price on screen is a verified real-world price.

## Before (owner, 10 minutes)
1. Close any earlier walkthrough or owner-tour window (Ctrl+C). Only one demo can run at a time; the launcher tells you if one is still open.
2. From the repository root run `.venv\Scripts\python scripts\walkthrough_server.py`. It starts a fresh, isolated demo database; email is never sent.
3. Open the address it prints and sign in with the email and the one-run password it prints.
4. Check the dark ribbon at the top says "Demo workspace: sample data throughout. Prices are samples, not real quotes." Leave the browser on the **Today** page.
5. Have the feedback sheet ready (vault: `01 Projects/manors.ai/docs/BuilderSim Walkthrough Feedback Sheet.md`, printed or on a second screen). Write down your prediction: which task do you think will confuse him most?
6. Ask his trade. The app can price only a framed interior wall by hand today; if he works in another trade, tell him the scenario is a stand-in.

**Say this first:** "This is an early estimating tool. **Every price and wage in it is sample data, not a real quote:** the supplier is made up and the labor rate comes from a stored sample file. I want to see where it's clear and where it isn't, so please think out loud. You can't break anything. I'm testing the software, not you."

## Reset (any time)
If something gets into a strange state, or before a second person tries it: press Ctrl+C in the launcher window, run the launcher again, and sign in with the new password it prints. Every run starts from the same fresh demo data. Your development database is never touched.

## The scenario (read it to him)
"A homeowner, Ms. Rivera, wants one interior wall framed in her bathroom remodel, ZIP 97202. You measured the wall with a tape: **12 feet long, 8 feet high**. Use the app to get to a price you could show her, then plan the work for next week."

## Tasks he tries without help (one at a time; note where he hesitates)
| # | Task | What "done" looks like |
|---|---|---|
| 1 | Start a job for Ms. Rivera | a job named for her exists |
| 2 | Enter the wall measurements you took | Measure shows Wall A length and height "ready" |
| 3 | Get them into the estimate | the job page lists a work item for Wall A |
| 4 | Find out where one of the prices came from | he opens "Where the numbers come from" (or a line's source) |
| 5 | See what Ms. Rivera would see | he opens the proposal |
| 6 | Put the work on next week's schedule | a work block shows on the job's schedule |
| 7 | Find last week's open jobs and how the business is doing | he opens Jobs, then Reports |
| 8 | Give Ms. Rivera a login **and** let her see this job | Customers: enter her email, choose "Customer (portal access)", Invite; on her page that opens, choose the Rivera job under "Jobs owned by this user" and press Assign job; the job is listed there |

If he is stuck for about 60 seconds, ask "What are you looking for?", then let him continue or move to the next task. Count that as **needed help**.

## Feedback record (fill during the session)
| # | Done without help? (yes / with help / no) | Time (about) | Where he hesitated or what he said (his words) | Severity (blocks / slows / cosmetic) |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |
| 6 | | | | |
| 7 | | | | |
| 8 | | | | |

## Questions after he has tried it (ask in this order, write his words)
1. In your own words, what does this app do?
2. What was the most confusing moment? What did you expect to happen instead?
3. Which words on the screens did not sound like how you talk about the work?
4. Walk me through how you price a job today, the last time you did it. What tools do you use?
5. Would you trust the price it gave? What would make you trust it more, or less?
6. What did it show that you did not need? What did you need that it did not show?
7. On a job site, would you use this on your phone, a tablet, or back at the truck or office?
8. If you could change one thing, what would it be?

Record answers with the rules of the Customer Interview Guide in the owner's vault (anonymous role, consent before quoting).

## Other known limitations (tell him only if he asks, and record that he asked)
- **All prices and wages are samples** (also said in the opening script). "Golden" is a fictional supplier; the carpenter wage is read from a stored sample file, not looked up live. They show a SAMPLE tag. Never quote a customer from this build.
- **Measuring by hand feeds the estimate for one interior wall (Wall A, length and height in feet).** Other hand measurements are kept as traced notes, not priced.
- **The room scan is a simulated preview.** The phone and tablet scanning apps are built but not yet tested on real devices.
- **Labor rates are demo wages recorded for the Portland area (ZIPs 97201 to 97230).**
- **Customer portal access is an invitation by email;** in this demo the email is held in the dev outbox (More or Admin, System, Dev email outbox), never sent, so Ms. Rivera cannot actually sign in during the walkthrough. Task 8 ends when her job is assigned.
- This is the UX branch `ux/contractor-flow`; it is not merged or deployed.

## After (owner, 15 minutes)
- Copy the feedback table and his answers into the vault product study for BuilderSim (Product Study Template sections P1 and P7).
- Mark each problem: blocks the work, slows the work, or cosmetic. Blockers come first in the next change list.
- Compare with your prediction: what surprised you?
