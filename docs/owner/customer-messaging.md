# Owner Guide: Two-Way Customer Messaging

Status: software COMPLETE and machine-tested (14 focused tests plus
browser acceptance and tour coverage); owner manual acceptance pending.

## What it is

A simple, persistent project conversation per customer, not a chat
product. The stakeholder flow works end to end: you write "We'll
arrive Tuesday at 9 AM", the customer replies "Can we make it 10 AM
instead?", you answer "Yes, 10 AM works", and the whole exchange stays
visible to both sides in order.

## What customers can do

- Read every message in their thread (Messages tab, chronological,
  labeled You / Contractor with timestamps).
- Send plain-text messages: a general one from Messages, or a
  job-scoped one from their job page (those carry a job label and
  appear under "Messages about this job").
- Nothing else: no editing, no deleting, no attachments, no seeing any
  other customer's thread.

## What you (admin) can do

- Everything you already did: compose from a user's page (subject,
  kind, optional job), which also sends the email notification as
  before.
- See customer-authored messages clearly labeled "Customer" with a
  "from customer" badge, on the user's page and in Communications
  (which now shows both directions).

## How attribution works (and why it is trustworthy)

Every message row records who wrote it server-side. A customer message
is stored with the author equal to the thread's customer, taken from
the logged-in session only; nothing submitted in the form can change
sender or target (tested with forged ids). Job-scoped replies require
owning that job (a foreign job answers 404). Timestamps are set by the
server. Existing historical rows needed no migration and are correctly
classified: admin-authored or system rows read as Contractor.

## What is NOT supported (deliberate)

Attachments, SMS, push, read receipts, typing indicators, realtime
sockets, AI replies, customer editing/deleting, and email
notifications TO you when a customer writes (that last one is the
documented future enhancement; check Communications or the user page
for new customer messages).

## Deleted customers

Tombstoning a customer keeps the whole conversation readable: bodies,
order, and direction labels survive, attached to the anonymized
account. Your communication history is never silently erased.

## Manual acceptance steps (owner)

1. Start the app, log in as admin, open a test customer's page, send
   "We'll arrive Tuesday at 9 AM."
2. Log in as that customer (or use a second browser), open Messages,
   confirm the message shows as Contractor with a timestamp.
3. Reply "Can we make it 10 AM instead?" and confirm it appears as
   You.
4. As admin: the user page shows the reply labeled Customer, and
   Communications shows a "from customer" row. Reply "Yes, 10 AM
   works."
5. As the customer: the full three-message conversation reads in
   order. Reload the page; it is all still there.
6. On a job the customer owns, send a job-scoped message from the job
   page and confirm the job label.
7. Try to submit an empty message: it is refused with a plain error.
