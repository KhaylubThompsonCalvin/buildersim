# Measurement Hardware Integration: Research and Design Spec

Dated 2026-09-01. Status: RESEARCH AND DESIGN ONLY. Nothing in this
document is implemented; the software provider boundary it targets IS
implemented (see `webapp/services/measurement.py` and the ingestion API).

Honesty note: this spec is written from platform knowledge current to
early 2026 and deliberately avoids precise claims (exact API names, OS
version gates, model benchmark numbers) that must be re-verified against
official documentation at implementation time. Every section lists what
requires verification. No RGB depth model is claimed construction-grade
anywhere in this document; that claim would require ground-truth evidence
this project does not yet have.

## The provider boundary every integration targets

```
Native capture app or bridge
    -> POST /api/jobs/<slug>/measurements
       {provider_id, client_ref, device_info, measurements: [...]}
    -> validated, capture session recorded, rows land UNVERIFIED
    -> contractor confirms/corrects on the measure page
    -> engine input
```

Contract guarantees the hardware side can rely on: strict item validation
(label, positive Decimal value, known unit, known method, confidence),
idempotent resubmission via client_ref, human-verified rows never
overwritten, provider identity and device info recorded on the capture
session, and confirmation always required (provider output is evidence).

What future native clients will need that does NOT exist yet, by design:
a token-based API credential scheme. Today the API rides the admin browser
session; a scoped device token design is a deliberate later step.

## 1. Apple RoomPlan / LiDAR

- Integration architecture: a small native iOS app (Swift) runs the
  RoomPlan scanning experience, extracts wall/opening dimensions from the
  captured room model, and submits them to the ingestion API as
  provider_type lidar_roomplan with per-surface keys (wall_a.length
  style), confidence derived from RoomPlan's own surface classification
  confidence, and device_info from the device model.
- Native requirement: RoomPlan is an iOS framework; it requires Xcode on
  macOS to build and a LiDAR-equipped iPhone/iPad to run. There is no
  browser or Windows path to RoomPlan. VERIFY at implementation: current
  minimum iOS version and device list.
- Data produced: a structured room model (surfaces with dimensions and
  categories: wall, door, window, opening); dimensions are metric.
- Bridge strategy: the app converts meters to the project's unit, maps
  surfaces to measurement items, and POSTs one capture session per scan
  with client_ref = scan UUID (idempotent retry-safe).
- Provenance: source `api:<provider_id>`, method lidar_roomplan,
  captured_at from scan completion, session device_info.
- Supported-device detection: the app gates on LiDAR presence and reports
  capability honestly; unsupported devices fall back to manual entry.
- Security: same rules as the API today plus the future device token;
  no raw scan imagery is uploaded, only derived dimensions.
- Offline: capture offline, queue submissions, replay by client_ref.
- Limitations: dimensional accuracy is adequate for takeoff-level
  estimating, not layout; complex or cluttered rooms degrade surface
  extraction; the contractor confirmation gate is the control for this.

## 2. Android ARCore Depth

- Architecture: a native Android app (Kotlin) using ARCore's Depth API;
  the operator marks endpoints on screen and the app computes distances
  from hit-test/depth data, then submits via the same API contract
  (provider_type arcore_depth).
- Native requirement: Android Studio toolchain; ARCore-certified device.
  Depth quality varies widely: time-of-flight equipped devices do far
  better than pure motion-stereo. VERIFY: current Depth API surface and
  the certified-device list.
- Data produced: point-to-point distances the operator chose, not a room
  model; expect lower structure than RoomPlan.
- Confidence: derive from ARCore's depth confidence data where exposed;
  default medium/low and let the human gate carry the trust.
- Security/offline/provenance: same pattern as RoomPlan.
- Limitations: metric scale from motion stereo drifts; bright/low light
  and textureless walls hurt; never label ARCore output high confidence
  by default.

## 3. Bluetooth laser / IoT devices

- Candidates: laser distance meters with Bluetooth LE (several major tool
  brands publish SDKs or BLE GATT profiles). VERIFY per vendor: SDK
  availability, license terms, and whether the BLE profile is documented
  or reverse-engineered (avoid reverse-engineered profiles for product
  use).
- Browser path: Web Bluetooth exists in Chromium-family browsers only and
  is unavailable on iOS browsers; it could enable a no-app flow for some
  desktops/Android but cannot be the only path. VERIFY current support
  matrix.
- Architecture options: (a) the native capture apps above pair with the
  laser and relay readings; (b) a small desktop bridge; either way the
  reading enters as method laser with the device identity in
  device_info and high confidence (a laser reading is a real measurement;
  the human still confirms placement semantics: WHAT was measured).
- Pairing security: standard BLE pairing through the OS; the application
  never stores pairing secrets.

## 4. RGB metric depth (camera-only research path)

- Candidates: open metric-depth models (the Depth Anything family's
  metric variants among them). License review required per model and per
  checkpoint before any commercial use; training-data license terms can
  differ from code licenses. VERIFY before any adoption.
- Requirements: PyTorch-class runtime, hundreds of MB of model weights,
  and meaningful inference compute; none of that belongs in this Flask
  app. If pursued, it runs as a separate inference service behind the
  same ingestion API.
- Metric reliability: monocular metric depth from arbitrary phone photos
  is NOT construction-grade on current evidence available to this
  project. Scale error varies with scene, lens, and distance. Any use
  would be as a low-confidence assistant whose output always requires
  correction/confirmation.
- Calibration hypothesis (recorded previously, still the plan): once
  verified field data accumulates (predicted vs laser-true dimension,
  device, distance, angle, lighting, method), statistical or ML
  calibration could learn systematic error per device/method. The
  confirm/correct loop and the actuals/measurement schema are what will
  generate that dataset. Ordinary regression is NOT the primary mechanism
  for deriving dimensions from images.

## Phase 12 implementation decision (recorded)

Real hardware integration is NOT implemented in this autonomous runway
because the gate conditions fail:

1. RoomPlan requires macOS/Xcode and a LiDAR device: not available here,
   owner device required.
2. ARCore requires an Android toolchain and certified device: same.
3. Bluetooth laser requires a physical meter: same.
4. RGB metric depth cannot be meaningfully tested for construction use
   without ground-truth hardware, and would drag a heavy ML runtime into
   scope without evidence of fitness.

What IS complete instead: the production ingestion contract, the provider
registry and capability model, the external-bridge fixture that exercises
the exact contract a native client will use, adversarial API tests, and
admin provider visibility. Physical-device acceptance is marked
OWNER DEVICE REQUIRED.

---

## Addendum (v1 completion runway, 2026-09-01): toolchains, licensing, and MeasurementRef mapping

Written after the device authentication layer, device API v1, and the
contract fixtures shipped. The integration surface each platform targets
is now concrete: authenticate with a device credential, POST the
contract, land unverified.

### Per-platform requirements table

| Platform | Toolchain | Hardware | Data produced | MeasurementRef mapping | Licensing/commercial | Testing without hardware |
|---|---|---|---|---|---|---|
| RoomPlan (iOS) | Xcode on macOS, Apple Developer Program (paid annual) for device deploy/distribution | LiDAR iPhone/iPad | structured room: walls/doors/windows/openings with metric dimensions | method lidar_roomplan; key per surface (wall_a.length); confidence from surface classification; device_info from model | Apple frameworks usable in App Store/enterprise apps under the developer agreement; VERIFY current terms at implementation | contract fixtures (done); UI states (done); everything past the bridge needs the device |
| ARCore Depth (Android) | Android Studio; Google Play deploy | ARCore-certified device (ToF sensor strongly preferred) | operator-selected point distances; depth images | method arcore_depth; keys chosen by operator flow; confidence from depth confidence where exposed, default medium/low | ARCore SDK under Google's terms, generally commercial-friendly; VERIFY current terms | same as above |
| Bluetooth laser meters | vendor SDK (Leica/Bosch classes publish them) or documented BLE GATT; native app hosts the pairing | the physical meter | single distances, high accuracy | method laser; confidence high; device_info from meter identity | per-vendor SDK license; AVOID reverse-engineered profiles for product use; VERIFY per vendor | fixture laser.json exercises the contract |
| RGB metric depth | separate inference service (PyTorch-class), NOT in this Flask app | any camera, plus ground-truth hardware to validate | dense relative/metric depth; scale reliability is the open problem | method rgb_metric_depth; confidence low by default, always | model-specific: code license AND weights license can differ; some metric checkpoints restrict commercial use; VERIFY per model before adoption | fixture rgb_depth.json; accuracy claims impossible without ground truth |

### Standing decision

Unchanged from the original spec and re-affirmed with the software side
now complete: implementation is OWNER DEVICE REQUIRED on all four paths.
What a native developer needs on day one now exists: the credential
scheme, the versioned contract, the fixtures, the admin registration
surface, and the confirm/correct trust gate that makes device error
survivable.
