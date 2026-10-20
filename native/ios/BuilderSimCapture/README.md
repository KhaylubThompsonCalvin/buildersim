# BuilderSim Capture (iOS, RoomPlan/LiDAR)

The first real native measurement client for Manors.ai BuilderSim:
Swift/SwiftUI + Apple RoomPlan. SOFTWARE ONLY at this stage; nothing
here claims physical acceptance (that is the owner-device runbook:
docs/owner/native-measurement-physical-acceptance.md).

## What it does

Scan a room with RoomPlan, review every extracted dimension behind a
human confirm/correct gate, then upload to the EXISTING BuilderSim
device ingestion API (contract device-capture/v1, provider id
`ios-roomplan`). Everything lands UNVERIFIED on the server; the
contractor confirms on the measure page. The app never invents
success: offline or failed uploads say so.

## Project layout decision

This lives inside the BuilderSim repo at `native/ios/` (documented
choice: one repo keeps the wire contract, fixtures, and client in
lockstep; the Xcode project never touches the Flask app, and the V1
web branch is untouched). The Xcode project file is generated, not
hand-written: install XcodeGen (`brew install xcodegen`) and run
`xcodegen generate` in this directory, then open
`BuilderSimCapture.xcodeproj`. Alternative without XcodeGen: create an
iOS App project named BuilderSimCapture in Xcode (iOS 17+, SwiftUI)
and drag the `Sources/` and `Tests/` folders in; add the camera usage
string from project.yml.

## Requirements

- Mac with Xcode 15+ (OWNER DEVICE REQUIRED: none exists in this
  development environment; this code has not been compiled yet)
- Physical iPhone Pro / iPad Pro with LiDAR for real capture
  (RoomPlan does not scan in the simulator)
- A BuilderSim device credential (`bsd_...`) from /admin/devices and
  the server's base URL (enter both in the app's Settings; stored in
  the Keychain, never hardcoded)

## What the simulator can prove vs a physical phone

Simulator/Mac tests CAN prove: normalization math (meters to feet,
precision, keys, confidence mapping), payload construction matching
the server contract byte-for-byte (fixtures/), validation limits,
unsupported-device UI state, settings/keychain flow, and upload/error
handling against a mocked transport. ONLY a physical LiDAR device can
prove: an actual RoomPlan scan, real-world dimension accuracy, capture
UX in a real room, and the end-to-end persistence run in the owner
runbook.

## Server-side contract tests

The repo's Python suite posts this client's exact example payload
(fixtures/normalized_upload_example.json) against the live endpoint,
so the Swift payload shape and the server contract cannot drift apart
silently.
