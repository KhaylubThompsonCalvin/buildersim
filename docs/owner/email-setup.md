# Owner Guide: Real Email Delivery

Status (2026-09-02): software COMPLETE and PARTIALLY OWNER-VERIFIED.
You created the Resend account, verified manors.ai for sending,
configured the local .env, and PHYSICALLY received both the test email
and a real signup verification email in Gmail; a real END_USER
activated and logged in. Still pending in a real mailbox: Forgot
password and resend verification (steps 6 and 7 below). Production
SMTP/BASE_URL for a public host remains OWNER CREDENTIAL REQUIRED.
Nothing here weakens verification: an account with an unverified email
can never log in, in any mode, ever.

Runtime check whenever something looks off: open /healthz on the
RUNNING server and read email_provider. If it says outbox while you
expected smtp, you are talking to a stale or unconfigured process.

## The ideas, in plain language

**Transactional email** is one-at-a-time mail your application sends
because a user did something: verify your address, reset your password,
your password was changed. It is not marketing mail, and it needs a
provider built for reliable one-off delivery.

**Why Manors needs it:** a customer proves they own their email address
by opening a link only that mailbox receives. That proof is the whole
identity model for end users, which is why "just skip verification"
is never an option.

**SMTP** is the standard protocol for submitting mail. BuilderSim
speaks plain SMTP, so any transactional provider with SMTP support
works and no vendor is wired into the code.

**SPF** is a DNS record listing which servers may send mail for your
domain. **DKIM** is a DNS-published signing key proving a message
really came from your domain. Providers require you to add both (plus a
domain-verification record) before they will send as manors.ai;
without them, Gmail and Outlook distrust or reject the mail. This is
why the sender must be an address on YOUR domain (accounts@manors.ai
style), never a spoofed personal Gmail.

**Development outbox vs real email:** in development, every message is
stored locally and viewable at /admin/outbox; nothing ever leaves your
machine, and the whole test suite runs on this. Real SMTP activates
ONLY when you configure it, and failures are recorded honestly, never
faked as success. In production the dev outbox does not exist.

## Recommended provider

**Resend** for initial testing: SMTP host `smtp.resend.com`, username
literally `resend`, password = an API key, free tier suitable for
low-volume testing, quick domain verification, no code lock-in (it is
just SMTP). **Postmark** is the strong alternative with famously good
transactional deliverability but a small trial and paid plans sooner.
Either works unchanged with BuilderSim. Which to pay for long-term is
an OWNER DECISION.

## Configure it locally (no secrets in Git, ever)

1. Copy `.env.example` to `.env` (`.env` is gitignored; verify with
   `git check-ignore .env`).
2. Fill in the SMTP values from your provider. Never paste credentials
   into chat, notes, or committed files; they live only in `.env` or
   real environment variables.
3. Check the configuration:
   `.venv\Scripts\python -m flask --app webapp email-status`
   (prints set/MISSING per variable; never prints secret values).
4. Send yourself a test:
   `.venv\Scripts\python -m flask --app webapp email-test`
   It reports "accepted by provider" or "send failed" honestly; the
   attempt is recorded in email_events either way. Then check your
   actual inbox: acceptance by the provider is not the same thing as
   arrival.

## Prove the real flows end to end

5. **Create account:** with `.env` configured and the app running, log
   out, click Create account, and use an email address you control.
   The verification email should arrive in that real mailbox; open the
   link, log in.
6. **Forgot password:** request a reset for that same account; the
   reset email should arrive; set a new password; notice the "Your
   password was changed" notice that follows.
7. Missing email? The Resend verification button (on the check-your-
   email page, or /auth/resend) issues a fresh link; only the newest
   link works. Mistyped your email at signup? Just sign up again with
   the correct address; the mistyped pending account can never be used
   and its link expires in 2 days.

## Credential hygiene

- Rotate by generating a new API key at the provider, updating `.env`,
  and revoking the old key there. `email-status` then `email-test`
  confirms the swap.
- NEVER in Git: `.env`, SMTP passwords, API keys, provider dashboards'
  DNS values are fine to commit in docs but the credentials are not.
- Production uses the same variables as real environment variables in
  the host's secret store (see docs/owner/production-deployment.md),
  plus `BUILDERSIM_BASE_URL=https://<your public origin>` so emailed
  links point at the real site instead of localhost.

## What only you can do (OWNER CREDENTIAL REQUIRED)

1. Create the provider account (no paid plan needed to start).
2. Add manors.ai as a sending domain there.
3. Add the DNS records the provider shows you (SPF, DKIM, domain
   verification) at your DNS host. Nothing here changes DNS for you.
4. Generate the SMTP credential and put it in `.env`.
5. Run email-status, then email-test, then confirm the message
   physically arrived in your inbox.

Steps 1 through 5 were completed and owner-verified on 2026-09-01
(test email physically received). The signup verification flow was
also owner-verified for real. Remaining real-mailbox checks: Forgot
password (step 6) and resend verification (step 7).
