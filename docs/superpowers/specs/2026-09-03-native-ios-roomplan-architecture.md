# Native iOS RoomPlan Client Architecture (2026-09-03)

Branch feat/native-measurement-ios-roomplan (based on the pre-merge V1
head c804a4c; the V1 branch itself is untouched). SOFTWARE ONLY: this
code has never been compiled (no Mac exists in this environment) and
claims no physical acceptance.

## Placement decision

The client lives IN this repo at `native/ios/BuilderSimCapture/`
(documented choice): one repo keeps the wire contract, the shared
fixture, the Swift client, and the Python contract tests in lockstep,
and the Flask app is never imported by or importing the native code.
The Xcode project is generated (XcodeGen project.yml), never a
hand-written pbxproj.

## Exact backend surface used

1. `POST /api/device/v1/jobs/<slug>/measurements` (existing,
   unchanged): contract device-capture/v1, strict body allowlist,
   client_ref idempotency, everything lands unverified.
2. `GET /api/device/v1/jobs` (ADDED on this branch): job selection for
   capture clients under the same bearer credential and
   measurements:ingest scope. Design decision: choosing WHERE to
   ingest is part of ingesting, so no new scope (and no schema change)
   was introduced; the response is slug/name/status ONLY, and a device
   still cannot read measurements, estimates, customers, or anything
   else. Auth matrix and field-minimalism are tested.
3. Provider registry (ADDED): `ios-roomplan`, type external_device,
   simulated FALSE (available in production, unlike the dev-only
   external-fixture), ingestion-only: the server-side capture() path
   refuses with a named error so no web flow can pretend to run it.

## Authentication mapping

The app stores the server base URL and one `bsd_<id>.<secret>`
credential in the iOS Keychain (never UserDefaults, never hardcoded,
never logged). Every request sends `Authorization: Bearer bsd_...`.
Server semantics preserved: generic 401s, scope 403, rate limit 429;
the credential is never a login and the app has no session concept.

## RoomPlan -> MeasurementRef mapping

RoomPlan produces a processed CapturedRoom with walls/doors/windows/
openings; each surface carries dimensions in METERS (Float32) and an
Apple confidence. The adapter (compiled only where RoomPlan exists)
maps surfaces to a provider-neutral ScannedSurface so normalization is
a pure, platform-independent function:

- value: meters converted to feet as Decimal at the DOCUMENTED
  contract precision of 3 decimals, banker's rounding (0.001 ft is
  about 0.3 mm, finer than LiDAR itself; the precision choice is
  explicit, never a silent float round). Sent as a decimal STRING.
- unit: "ft" (contract-listed).
- key: stable identity: wall_1.length, wall_1.height, door_1.width,
  ... so resubmission updates unverified rows and confirmed rows are
  never overwritten (existing server rule).
- label: human name ("Wall 1 - length").
- method: lidar_roomplan (contract-listed).
- confidence: Apple's high/medium/low mapped 1:1 and NEVER upgraded;
  kept fully distinct from BuilderSim verification (server forces
  unverified regardless).
- captured timestamp: kept on every draft; capture UUID becomes
  client_ref ("roomplan-<uuid>") for idempotency; device_info carries
  model/OS.
- zero-sized dimensions are DROPPED, never sent as zeros.

## Human gate

The ReviewView shows every extracted value BEFORE upload: editable
(edits marked "edited"), excludable, each row labeled "RoomPlan ·
<confidence>", with explicit copy that the server holds everything
unverified until the contractor confirms in BuilderSim. Upload errors
are honest and named; offline never reports success; retry is safe by
idempotency.

## Test strategy (two suites, one fixture)

`native/.../fixtures/normalized_upload_example.json` is the shared
truth: the Swift ContractPayloadTests prove the client encodes exactly
that JSON; the Python tests/test_native_roomplan.py POSTS the same
file against the live endpoint (accepted, idempotent, precision
preserved, unverified, production-flag accepted for ios-roomplan and
refused for the dev fixture provider, malformed variants rejected,
job-list auth matrix). Swift unit tests additionally pin the
meters-to-feet math, stable keys, zero-drop, confidence mapping, and
validation mirroring: runnable on any Mac, no device needed.

## What the simulator can and cannot prove

CAN: all of the above logic, UI states including unsupported-device,
keychain settings, transport error handling (mock transport protocol
is in APIClient). CANNOT: an actual RoomPlan scan (RoomCaptureSession
is unsupported in the simulator), real-world accuracy, capture UX, or
end-to-end persistence from a physical room: those are the owner
runbook (docs/owner/native-measurement-physical-acceptance.md).
