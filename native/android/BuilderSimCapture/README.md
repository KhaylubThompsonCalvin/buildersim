# BuilderSim Capture (Android, ARCore Depth)

The Windows-developable native measurement client for Manors.ai
BuilderSim: Kotlin + Jetpack Compose + ARCore point-to-point
measurement, submitting through the EXISTING device-capture/v1
backend. SOFTWARE ONLY at this stage: authored, contract-bound to the
server suite, but NEVER COMPILED in the authoring environment (no
Android toolchain there); nothing claims physical acceptance.

## What it does

Settings (server URL + bsd_ device credential, stored in
EncryptedSharedPreferences) > authorized job selection via
GET /api/device/v1/jobs > AR measurement (aim the center reticle, Set
point at A, Set point at B; hits come from ARCore world coordinates
with DepthPoint preferred over Plane/Point; distance is Euclidean in
meters, converted to feet at a documented 3-decimal precision; screen
pixels and invented scale are never used) > review (confirm, edit
marked as edited, or exclude; every row labeled ARCore + confidence,
which is at most MEDIUM for depth hits and LOW otherwise, never high)
> upload (provider android-arcore, method arcore_depth, idempotent
client_ref, honest 401/403/404/429/offline errors). Everything lands
UNVERIFIED on the server until the contractor confirms in BuilderSim.

## Honest capability states

ARCore unsupported / Play Services for AR needs install / camera
permission missing / depth unsupported (measures still work via
plane and feature-point hits but are labeled LOW confidence; nothing
fakes metric depth) / ready.

## Build on Windows

1. Install Android Studio (bundles the SDK; no separate download).
2. Open `native/android/BuilderSimCapture/` as a project; let Gradle
   sync (Studio supplies Gradle; version pins in build files are
   marked VERIFY AT BUILD and Studio will offer updates).
3. Run the JVM unit tests: right-click `app/src/test` > Run tests
   (normalizer math, contract validation, JSON shape, accuracy-log
   CSV). These need no device.
4. A PHYSICAL ARCore-supported phone (Android 7.0+) with USB debugging
   is required for the app itself; the emulator supports AR only in a
   limited virtual-scene mode and proves nothing physical.

## Owner acceptance

Follow docs/owner/native-measurement-android-physical-acceptance.md
(H1-H16): reference measurements with tape/laser, three repeat runs,
persistence checks, and the CSV accuracy log (AccuracyLog.toCsv). No
pass/fail threshold is built in: acceptance policy is an owner
decision, with candidate options listed in the runbook.
