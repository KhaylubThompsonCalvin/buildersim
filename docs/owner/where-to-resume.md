# Where To Resume (2026-09-06)

## WHERE ARE WE?

V1 web software is complete and waiting only on YOUR acceptance and
merge call. Two native measurement apps are written: iOS is blocked
until you have a Mac; Android can be built and physically tested on
THIS Windows PC with your phone. Nothing new can be learned by more
coding; the next evidence comes from you.

## NEXT HUMAN ACTION

Install (or open) Android Studio, then open this folder as a project:

C:\Users\Admin\Projects\buildersim\native\android\BuilderSimCapture

Let Gradle sync, then right-click `app/src/test` and Run tests.

IF BUILD AND TESTS PASS
-> connect your physical Android phone (USB debugging on) and follow
   docs/owner/native-measurement-android-physical-acceptance.md from
   OWNER H2.

IF BUILD FAILS
-> copy the exact Gradle/compiler error text
-> bring it back to Claude (version pins are marked VERIFY AT BUILD
   and may simply need bumping).

## AFTER THE ANDROID PHYSICAL TEST

Run V1 final acceptance: docs/owner/final-v1-owner-acceptance.md,
Part 1 (a 2-minute health check) through Part 9, where only you can
say "I ACCEPT V1" and "MERGE IT" or "HOLD". (You may also interleave
V1 acceptance before the Android test; the two are independent. The
Higgsfield creative track has its own clock: credits expire
2026-09-17; Gate 1 approval is in the vault's Production Bible.)

Everything else (live pricing keys, hosting, iOS, laser) waits behind
those and is mapped in
docs/handoff/2026-09-06-buildersim-master-completion-map.md.
