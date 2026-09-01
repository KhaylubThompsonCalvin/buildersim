# Owner Training: Operating Manors.ai as the Administrator

Status: READY FOR OWNER. Do `database-training.md` first (or alongside).
Everything here runs against your development environment with the demo
seed; nothing touches production because production does not exist yet.

## Session 1: Accounts and access

1. **Create your admin** (if you have not):
   `.venv\Scripts\python -m flask --app webapp admin-create`
   Run it in a real terminal window; the password prompt is hidden and
   cannot be piped. Only an Argon2id hash is stored, anywhere, ever.
2. **Start the app**: `.venv\Scripts\python -m flask --app webapp run`
   then open http://127.0.0.1:5000 and log in.
3. **Reset a password** any time:
   `.venv\Scripts\python -m flask --app webapp admin-reset-password`
   (also logs that account out everywhere, on purpose).
   Know these three facts cold: an existing password can NEVER be
   recovered or displayed, by anyone, because only its Argon2id hash
   exists anywhere; it can only be changed or reset; and admin
   credentials and end-user credentials are entirely separate accounts
   (public signup can never create or touch an admin).
   Two recovery paths, one rule:
   NORMAL: the public Forgot password link works for every verified
   account, admins included: generic response, single-use emailed link,
   new password, every other session logged out, and a "your password
   was changed" notice afterward.
   EMERGENCY (local only): `flask admin-reset-password` at the
   terminal, for when you cannot receive email; it is deliberately
   absent from the web UI.
4. Try a WRONG password five times and note the lockout behavior, then
   wait or reset. Note that the error never tells an attacker whether the
   email exists.

## Session 2: Users, invitations, verification

Customers reach the portal through two doors, and you control both.
You can INVITE them (below), or they can SIGN THEMSELVES UP via the
Create account link on the login page: they choose a password, verify
their email from the link (dev outbox in development), and arrive at an
empty portal owning nothing until you assign a job. Self-signup can only
ever create end-user accounts; the server fixes the role.

1. Admin tab, Users: invite `test-customer@example.local` as an end user.
2. Open the Dev email outbox (Admin home). Find the invitation and its
   single-use link. In development NO real email leaves your machine; in
   production this outbox page does not exist.
3. Open the link (a private browser window keeps your admin session):
   set a password. That single act verifies the email and activates the
   account: you are now looking at the customer portal.
4. Back as admin: open the user, try Resend (old link dies, new one
   works), then Disable (their session dies instantly), then Reactivate.

## Session 3: The estimating day

1. New job: name it, ZIP 97201 (the demo wage area), create.
2. Measure: run the simulated scan, watch three measurements arrive
   UNVERIFIED with their source and confidence. Confirm the two Wall A
   values; correct Wall B (your correction becomes the value of record,
   marked corrected, method manual, high confidence). Add one manual
   measurement. Import two more via Import measurements (JSON). Note the
   trust rule at every step: nothing unverified can feed the estimate.
3. Add confirmed to estimate: the engine prices it. Read the roll-up
   right side: materials, burdened labor, overhead per labor hour,
   contingency, break-even, PRICE with margin AND equivalent markup.
4. Lineage: every number's source, date, confidence, rule. Find the
   recorded BLS wage and the price book rows.
5. Gaps: find the dashed "no sourced value" lines and the gaps panel.
   That honesty is the product.

## Session 4: Prices and settings

1. Price Book: add a real price (confirmed needs cost AND date; anything
   less saves as seed and stays excluded). Update it; open its page and
   read the history showing the PRIOR value, when, and your note.
   Deactivate it and see what "resolves unresolved" means on a Reprice.
2. Settings: change the business name; open any proposal and see it.
   Change the default target margin; create a NEW job and see the new
   margin (old jobs keep theirs; sealed revisions never change).
3. Staleness windows: read why BLS wages get 730 days while book prices
   get 90.

## Session 5: Revisions, Reprice, proposal

1. Open kitchen-smith, Revisions: two sealed revisions from different
   sample books, with the delta printed.
2. Change a price in the book, then Reprice: a third revision appears
   with its delta. Open revision 1: identical to before. That is the
   reproducibility promise working.
3. Proposal: read the internal banner, then the client sheet. No costs,
   wages, burden, overhead, break-even, or margin anywhere: the client
   document is built from a separate serializer, and three layers of
   tests keep it that way.

## Session 6: Actuals and analytics

1. Job, Actuals: record real labor hours for SOC 47-2031 and a material
   quantity for a SKU on the job. Watch the estimate-vs-actual panel
   compare ONLY the pairs where both sides exist, and name every gap.
2. Admin, Analytics: read each metric AND its definition. Find one that
   says UNAVAILABLE and say why rendering 0 there would be a lie.
3. Export a CSV and open it; check `docs/database/data-dictionary.md`
   for what each field means and its sensitivity class.

## Session 7: Communications

1. From the customer's user page, send a "Proposal available" message
   tied to their job. Find it in Communications with its honest delivery
   status, in the outbox with its body, and (as the customer) in the
   portal.

## Session 8: The security tour (be the attacker)

Log in as the test customer and try to break in. All of these must fail:

- /admin/ and /admin/database (403)
- /jobs/kitchen-smith and its lineage (403)
- /price-book and /settings (403)
- another customer's job by URL (404, not even a "forbidden" hint)

Then check the same catalog of protections in the test suite mapping:
`docs/owner/owner-tour-test-map.md`.
