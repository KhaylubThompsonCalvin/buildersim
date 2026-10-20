# Owner Runbook: Native Measurement Physical Acceptance (iOS RoomPlan)

Status: SOFTWARE COMPLETE ON BRANCH feat/native-measurement-ios-roomplan
(authored, contract-bound, server-tested; NEVER COMPILED: no Mac exists
in the development environment). Every step below is a human-only gate;
nothing here has been performed, and no accuracy number exists until
YOU measure one.

## Gate H1: Build environment (Mac required)

1. On a Mac with Xcode 15+: `brew install xcodegen`, then in
   `native/ios/BuilderSimCapture/` run `xcodegen generate` and open the
   project. (Manual alternative in the README.)
2. Set your Apple development team for signing (personal team works
   for a personal device). First compile is itself a gate: fix any
   SDK-version drift Xcode reports; the RoomPlan surface used is
   deliberately small (RoomCaptureView, RoomCaptureSession,
   CapturedRoom surfaces).
3. Run the Swift unit tests (Cmd-U): normalization math, payload
   encoding against the shared fixture, validation limits. Expected:
   all green on the simulator.

## Gate H2: Physical device

4. Install on an iPhone Pro / iPad Pro WITH LiDAR (iOS 17+). On a
   non-LiDAR device the app must show its honest unsupported state:
   check that too if you have one handy.
5. In BuilderSim (/admin/devices) create a device credential; in the
   app's Settings enter your server URL and the bsd_ token (it goes to
   the Keychain; you will never see it again in the app).
6. Choose a job from the list (this exercises the new device job-list
   endpoint end to end).

## Gate H3: Reference measurements (the honesty core)

7. Pick one real room. With a TAPE MEASURE, record at least: two wall
   lengths, one wall height, one door width, one door height. Write
   them down BEFORE scanning.
8. Scan the room with the app; on the review screen compare each
   extracted value against your tape numbers. Record the deltas in the
   accuracy table below. Exclude or correct anything wrong (that is
   the gate working, not failing).
9. Upload. In BuilderSim, open the job's measure page: every value
   must be there UNVERIFIED with method lidar_roomplan and the
   confidence the phone reported. Confirm one, correct one, and check
   both behaviors.

## Gate H4: Repeatability

10. Scan the SAME room 3 times (separate captures). Each upload must
    create its own session; re-tapping upload on the same capture must
    idempotently replay, never duplicate. Compare the three scans'
    values for drift and record them.

## Gate H5: End-to-end persistence

11. Restart the server; the measurements, sessions, and verification
    states must all survive. Build an estimate from confirmed values
    only.

## Accuracy table (fill with REAL numbers only)

| Dimension | Tape (ft) | Scan 1 | Scan 2 | Scan 3 | Max delta | Acceptable? |
| --- | --- | --- | --- | --- | --- | --- |
| Wall A length | | | | | | |
| Wall B length | | | | | | |
| Wall height | | | | | | |
| Door width | | | | | | |
| Door height | | | | | | |

No number in this table may ever be invented, estimated, or copied
from marketing material.

## Owner acceptance declaration

When H1-H5 are done and the table is filled, declare (in your words):
"iOS RoomPlan capture PHYSICALLY ACCEPTED" (optionally with accuracy
caveats), or list what failed. Until that declaration exists, every
document in this repo continues to say OWNER DEVICE REQUIRED, and no
one may claim RoomPlan is physically verified.
