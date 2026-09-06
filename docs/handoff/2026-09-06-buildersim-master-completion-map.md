# BuilderSim Master Completion Map (2026-09-06)

One page of truth across every track. All three branches verified at
origin parity with clean trees on 2026-09-06. Status vocabulary:
DONE (owner-verified real world) / SOFTWARE COMPLETE (machine-accepted
code) / OWNER PENDING (human-only) / BLOCKED (named external blocker) /
POST-V1 (deliberately deferred).

## TRACK A: V1 WEB

Branch `feat/v1-completion-runway`, HEAD `c804a4c` (frozen since
2026-09-03; NOT merged).

- SOFTWARE COMPLETE: the entire frozen V1 scope: estimator, jobs,
  proposals, scheduling/crews, two-way messages, actuals/analytics,
  price book + history + supplier CSV, Price Intelligence foundation
  and provider validation harness, auth/signup/recovery,
  Account/Delete, production-readiness software, device server
  contract, action dashboard + contextual help. Evidence:
  docs/acceptance/2026-09-03-v1-pre-merge-evidence.md (427 tests,
  v1 35/35 with 22-surface x 5-viewport sweep, signup 60/60, auth
  75/75, tour 17/17, migration/downgrade/drift green, scans clean).
- DONE (owner-verified): Resend/manors.ai sending, real test and
  signup-verification emails physically in Gmail, real END_USER
  activation and login, live /healthz smtp check, admin credentials.
- OWNER PENDING: the nine-part sequence in
  docs/owner/final-v1-owner-acceptance.md ending with "I ACCEPT V1"
  and the merge call. Next action: Part 1 health check (2 minutes).
- BLOCKED: nothing. POST-V1: see Track E.

## TRACK B: NATIVE iOS (RoomPlan/LiDAR)

Branch `feat/native-measurement-ios-roomplan`, HEAD `c4f2d75`.

- SOFTWARE COMPLETE: SwiftUI client (capability gate, Keychain
  credentials, device-scoped job selection, RoomCaptureView capture,
  pure normalizer at documented 3-decimal-feet precision, human review
  gate, idempotent honest upload), real `ios-roomplan` provider,
  `GET /api/device/v1/jobs`, Swift tests authored. Evidence: 435
  Python tests green on the branch; the Swift example payload is
  posted against the live endpoint by tests/test_native_roomplan.py.
- BLOCKED: PHYSICAL TEST BLOCKED BY MAC ACCESS (no Mac/Xcode; Apple
  signing cannot and will not be bypassed). Code has NEVER been
  compiled; no accuracy claim exists.
- OWNER PENDING (once a Mac exists): gates H1-H5 in
  docs/owner/native-measurement-physical-acceptance.md. Next action
  when unblocked: xcodegen generate + Cmd-U.

## TRACK C: NATIVE ANDROID (ARCore Depth)

Branch `feat/native-measurement-android-arcore`, HEAD `9afbe58`
(based on the iOS branch head; carries all its backend additions).

- SOFTWARE COMPLETE: Kotlin/Compose client (honest four-state
  capability gate plus depth check with no fake fallback, encrypted
  credential storage, job selection, center-reticle point-to-point
  measurement from ARCore world coordinates, review gate, idempotent
  upload, accuracy-log CSV tooling with no invented threshold), real
  `android-arcore` provider. Evidence: **440 pytest passed** on the
  branch (fixture accepted/idempotent/unverified/production, foreign
  job 404, revoked 401); official-ARCore research classified
  VERIFIED/INFERRED/VERIFY-ON-DEVICE in the architecture spec.
- BLOCKED (soft): ANDROID BUILD NOT EXECUTED: no Android toolchain in
  the agent environment; the owner's Windows PC can clear this.
- OWNER PENDING: H1-H16 in
  docs/owner/native-measurement-android-physical-acceptance.md.
  Next action: OWNER H1: install Android Studio, open
  native/android/BuilderSimCapture, sync, run the JVM tests.

## TRACK D: LIVE PRICING

On the V1 branch (software) + owner gates.

- SOFTWARE COMPLETE: Price Intelligence foundation, observation
  identity metadata, cautious matching, Why-this-price and
  disagreement explainers, provider ingestion pipeline with sanitized
  raw evidence and SHA-256 fingerprints, provider health/events,
  validation harness with synthetic playback (dev-only), 1build field
  map isolated for onboarding correction.
- OWNER PENDING: 1build account + EXTERNAL key into .env
  (docs/owner/1build-onboarding.md), then the 9-material controlled
  sample (docs/owner/material-provider-validation-sample.md), then
  the adopt/do-not-adopt decision. Lowe's: OWNER
  ONBOARDING/CREDENTIAL REQUIRED; portal docs still unreadable,
  everything VERIFY AT ONBOARDING.
- BLOCKED: live request layers await readable vendor docs at
  onboarding (one field-map correction each). POST-V1 by scope
  freeze: none of this gates the merge.

## TRACK E: PRODUCTION / HARDWARE / POST-V1

- OWNER PENDING (gate LAUNCH, not merge): hosting, domain, HTTPS,
  production SMTP + BASE_URL (activation checklist in
  docs/owner/production-deployment.md).
- POST-V1 / not started: Bluetooth laser client (NOT STARTED),
  RGB metric depth (RESEARCH ONLY, no code), verified unit
  conversions, portal enrichments, admin notification email,
  ZIP-CBSA completion, productivity tuning, Tableau, Visual
  Experience Layer integration (creative track separate; Higgsfield
  credits expire 2026-09-17).

## Frozen recommended order

1. Android local build + JVM tests (OWNER H1: the only step that
   unblocks new evidence today).
2. Android physical device acceptance (H2-H16).
3. V1 final owner acceptance (final-v1-owner-acceptance.md Parts 1-8).
4. Merge decision (Part 9).
5. Live provider decision (1build sample, then adopt or not).
6. Laser hardware (later).
7. RGB depth research (later).

Rationale: Android is the only track where the owner's existing
hardware (Windows PC + Android phone) can produce new real-world
evidence immediately; V1 acceptance is independent and can interleave,
but the build attempt is the highest-information next step.

**DO NOT START ANOTHER MAJOR HARDWARE FEATURE UNTIL ANDROID BUILD OR
DEVICE EVIDENCE EXISTS.**
