# Manors.ai / BuilderSim Handoff: CURRENT (2026-09-06)

THE authoritative handoff. Supersedes
[2026-09-03-chatgpt-handoff-pre-merge.md](2026-09-03-chatgpt-handoff-pre-merge.md)
for overall state (that document remains the definitive V1-scope
record). A fresh session resumes from THIS file plus the
[master completion map](2026-09-06-buildersim-master-completion-map.md).

## 1. What this is

BuilderSim: construction estimating and operations for a solo
contractor under Manors.ai. Measurements behind a human trust gate,
engine-priced estimates with source lineage, sealed immutable
revisions with explicit-only Reprice, client-safe proposals,
scheduling, two-way messaging, actuals, honest analytics, price book
+ Price Intelligence, and a device-capture contract now served by two
authored native clients. Trust rules (never invent a number, named
gaps, admin/END_USER walls, secrets never in chat/Git, no U+2014) are
unchanged and test-enforced.

## 2. The three branches (all verified 2026-09-06, origin parity, clean)

- **V1 WEB** `feat/v1-completion-runway` @ `c804a4c`: frozen, READY
  FOR FINAL OWNER ACCEPTANCE AND MERGE DECISION. Evidence: 427 tests,
  v1 35/35, signup 60/60, auth 75/75, tour 17/17
  (docs/acceptance/2026-09-03-v1-pre-merge-evidence.md).
- **NATIVE iOS** `feat/native-measurement-ios-roomplan` @ `c4f2d75`:
  SOFTWARE COMPLETE, backend contract tested (435 tests), NEVER
  compiled: **PHYSICAL TEST BLOCKED BY MAC ACCESS** (no Mac/Xcode;
  Apple signing is not bypassable and we do not try). No accuracy
  claim exists.
- **NATIVE ANDROID** `feat/native-measurement-android-arcore` @
  `9afbe58` (based on the iOS head): SOFTWARE COMPLETE, backend
  contract tested (**440 pytest passed, 0 failures, 13 assemblies**),
  ANDROID BUILD NOT EXECUTED (no toolchain in the agent environment):
  **PHYSICAL ANDROID DEVICE REQUIRED**.

Migration head everywhere: `10deb2c5bab1`; 22 tables; no schema drift.

## 3. Pricing status

Price Intelligence foundation + provider validation harness are
software-complete on the V1 branch (observations, identity metadata,
cautious human-confirmed matching, deterministic explainers, sanitized
raw evidence, honest provider health). Live 1build is OWNER
DECISION/CREDENTIAL REQUIRED (runbook: docs/owner/1build-onboarding.md;
9-material sample plan ready); Lowe's is OWNER ONBOARDING REQUIRED
with vendor docs still unreadable. None of this gates the V1 merge.

## 4. Why iOS is blocked and Android is next

The owner has no Mac, so iOS stops at the Xcode gate honestly. Android
development runs fully on the owner's Windows PC with a physical
ARCore phone over USB: it is the only track that can produce new
real-world evidence today.

## 5. Exact resume point

OWNER: install/open Android Studio, open
`C:\Users\Admin\Projects\buildersim\native\android\BuilderSimCapture`,
let Gradle sync, run the tests under app/src/test (OWNER H1 in
docs/owner/native-measurement-android-physical-acceptance.md).
- If build and tests pass: connect a physical ARCore phone (H2-H8).
- If the build fails: capture the exact Gradle/compiler output and
  bring it back; the next Claude session fixes it (version pins are
  marked VERIFY AT BUILD and may need bumping).
In parallel or after: V1 final acceptance via
docs/owner/final-v1-owner-acceptance.md (Part 1 is a 2-minute health
check), ending with "I ACCEPT V1" and the merge call: both owner-only.

## 6. Owner-pending master list

Android H1-H16; V1 acceptance Parts 1-9 (delete step waivable only by
the owner's word); real-mailbox forgot-password and resend checks;
training Lesson 2 teach-back; headed tour; iOS H1-H5 once a Mac
exists; production credentials/hosting (launch, not merge); 1build and
Lowe's decisions; Higgsfield Gate 1 approval (creative track; credits
expire 2026-09-17).

## 7. Post-V1 (deliberately deferred)

Laser client (not started), RGB depth (research only), live provider
request layers, unit conversions, portal enrichments, admin
notification email, ZIP-CBSA, productivity tuning, Tableau,
experience-layer integration.

## 8. Standing rules for any session

Never merge, deploy, send real email, use real provider keys, claim
physical acceptance, or declare V1 accepted: those words belong to the
owner alone. DO NOT START ANOTHER MAJOR HARDWARE FEATURE UNTIL ANDROID
BUILD OR DEVICE EVIDENCE EXISTS.
