# Native Android ARCore Client Architecture (authored 2026-09-05)

Branch feat/native-measurement-android-arcore, based deliberately on
the iOS branch head c4f2d75 (it needs the device job-list endpoint and
provider-registry pattern added there; the iOS and V1 branches
themselves are untouched). SOFTWARE ONLY: no Android toolchain exists
in the authoring environment, so ANDROID BUILD NOT EXECUTED; the
backend contract tests DID run here.

## Why Android first for physical testing

The owner has no Mac, which blocks iOS RoomPlan at the Xcode gate.
Android development runs fully on Windows (Android Studio + a physical
ARCore phone over USB), making this the first physically testable
client.

## Official ARCore research (fetched 2026-09-05)

VERIFIED (from the official Depth developer guide and ARCore overview):
- Runtime depth check: `session.isDepthModeSupported(Config.DepthMode.AUTOMATIC)`;
  depth is DISABLED by default and enabled via
  `config.setDepthMode(AUTOMATIC)` + `session.configure(config)`.
- With depth enabled, `frame.hitTest()` returns DepthPoint trackables
  alongside Plane and Point, improving hits on non-planar and
  low-texture surfaces; a ToF sensor is NOT required for depth.
- Android 7.0+ on qualified devices (official supported-devices list
  exists); Google Play Services for AR required for AR-required apps;
  manifest can require `com.google.ar.core.depth`.
- AR-in-emulator guides exist (limited virtual scene; proves nothing
  physical).
INFERRED (standard, referenced but not restated verbatim by the pages
fetched): ArCoreApk.checkAvailability/requestInstall install flow;
Maven coordinate com.google.ar:core (version pinned 1.45.0 in the
build files, marked VERIFY AT BUILD); camera permission requirement.
VERIFY ON DEVICE: actual depth behavior and hit quality, GL pipeline
correctness (the code has never been compiled), tracking UX, exact SDK
version compatibility.

## Project structure

native/android/BuilderSimCapture: Gradle Kotlin DSL (root + app),
Compose UI for settings/jobs/review, one classic view-based
MeasureActivity holding the AR session with a minimal external-OES
camera-background renderer (the hello_ar pattern reduced to a
fullscreen quad; ARCore itself renders nothing). Pure logic
(Contract, Normalizer, AccuracyLog) has zero Android/ARCore imports
and is JVM-testable.

## Measurement design

Center-reticle point-to-point: Set point at A, Set point at B; the hit
is the first DepthPoint, else Plane, else Point from
frame.hitTest(center); the value is the Euclidean distance between the
two hitPose translations (WORLD meters; never screen pixels, never
invented scale). Tracking-lost and no-hit states are named; non-finite
or zero distances are refused, never zero-filled.

## Unit/precision and confidence policy

Meters to feet as BigDecimal at the documented 3-decimal HALF_EVEN
precision (same policy as the iOS client; about 0.3 mm, finer than any
phone sensor, explicit rather than silent). Confidence: depth-based
spans are at most MEDIUM, plane/point spans LOW; a phone camera never
claims HIGH, and ARCore producing a number never verifies anything:
the server lands every value unverified behind the contractor gate.

## Contract mapping

provider_id android-arcore (registered on this branch: real,
non-simulated, production-available, ingestion-only with a refusing
capture()); method arcore_depth (already contract-listed); keys
span_1..n; client_ref "arcore-<capture-uuid>" for idempotency;
device_info carries manufacturer/model/OS and whether depth was
active; credential is the existing bsd_ bearer in
EncryptedSharedPreferences, never logged. Job selection uses
GET /api/device/v1/jobs only: no free-typed foreign identifiers.

## Two suites, one fixture

native/android/.../fixtures/normalized_upload_example.json is posted
against the live endpoint by tests/test_native_arcore.py (accepted,
idempotent, precision preserved, unverified, production-flag accepted,
foreign job 404, revoked credential 401); the Kotlin ContractTest
encodes the same shape. JVM tests cover distance math, precision,
impossible values, stable keys, confidence caps, deselection,
validation mirroring, and the accuracy-log CSV: AUTHORED, not yet
executed (owner toolchain required).
