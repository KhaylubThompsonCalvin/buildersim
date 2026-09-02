# Owner Guide: The Customer Account Area and Self-Service Deletion

Status: software COMPLETE and machine-tested; owner manual acceptance
pending (use a disposable test account, never your admin).

## What the customer portal now is

Three tabs, customer-facing only: **My jobs**, **Messages**,
**Account**. No contractor internals (burden, margins, overhead,
suppliers, devices, crews, actuals) appear anywhere on the customer
side; that separation is enforced by authorization tests, not just by
navigation.

Account contains three small sections:

- **Profile**: their email, friendly status ("Active, email verified
  <date>"), member-since date. Nothing invented; only fields the
  system already holds.
- **Security**: explains that passwords are never stored or shown and
  routes password changes through the EXISTING emailed reset flow (one
  path for password management, no duplicate logic).
- **Data & Privacy**: what data lives where, plus the Danger Zone
  holding Delete account. Deletion lives here deliberately: never next
  to Log out, never one click away.

## How deletion works (deactivate + anonymize, never a cascade)

Why not a hard DELETE: in the schema, deleting a users row cascades
away that customer's message history (messages.user_id is ON DELETE
CASCADE) and detaches jobs, actuals, and capture sessions that are
YOUR business records. So self-service deletion tombstones the login
identity instead:

1. Requires the CURRENT password plus an explicit confirmation
   checkbox (two-step, never one click; CSRF enforced; admins are
   refused on this route; no other account can be named or targeted,
   the route only ever acts on the logged-in user).
2. Sends a confirmation email to the real address first, through the
   normal EmailProvider (real SMTP in production, outbox in
   development; the body never contains a password).
3. Then, atomically: every live sign-in/reset link is revoked, the
   email becomes an anonymous tombstone
   (deleted-<id>@account.invalid), the password hash is cleared, the
   account is disabled, and every session everywhere is invalidated.

Deleted: their login access and their email address on the account.
Retained: your jobs, measurements, revisions, proposals, schedules,
actuals, and the messages you sent them (audit trail), all still
consistently linked to the anonymized account row. Also retained:
email_events rows, because they are the honest record of what was
actually sent (documented product-integrity choice, not a legal
claim). The freed email address can sign up again later as a brand-new
account.

In the admin Users list a deleted customer appears as a disabled
account with a deleted-... address. Leave it that way; reactivating a
tombstone gives an account with no password and no real email.

## Verify it yourself (manual acceptance)

Use a disposable owner-controlled test account, NEVER your admin:

1. Log in as the test END_USER; confirm the nav is exactly My jobs,
   Messages, Account.
2. Open Account; check Profile shows only that account's email.
3. Check Security links to the password reset flow.
4. Open Data & Privacy; confirm Delete account sits inside the marked
   Danger Zone.
5. Try deletion with a WRONG password: it must fail with "That
   password is not correct" and the account must still work.
6. Delete with the right password plus the checkbox: you are signed
   out, shown a neutral confirmation, and login no longer works.
7. Confirm the deletion confirmation email arrived (real SMTP when
   configured).
8. As admin: your jobs and message history for that customer are still
   there; the user row shows disabled with a tombstone address.

## Deliberately deferred (not in this build)

Customer job-detail enrichment (status timeline, next visit,
documents, progress), customer-to-contractor message sending, an
authenticated in-app change-password form, and any data-export
feature. The Messages tab reads real persisted admin-to-customer
messages; sending from the customer side does not exist yet.
