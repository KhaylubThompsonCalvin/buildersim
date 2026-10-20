# Owner Runbook: Android ARCore Physical Acceptance

Status: SOFTWARE AUTHORED on feat/native-measurement-android-arcore,
backend contract verified by the Python suite; the Android app has
NEVER BEEN COMPILED (no toolchain in the authoring environment). Every
gate below is human-only; none may ever be marked complete by
automation, and no accuracy number exists until you measure one.

## OWNER H1: Install Android Studio (Windows)

Download from developer.android.com/studio, run the installer with
defaults (it bundles the SDK). Open
`C:\Users\Admin\Projects\buildersim\native\android\BuilderSimCapture`
as a project and let Gradle sync; accept any version updates Studio
suggests (pins are marked VERIFY AT BUILD). First compile is itself a
gate: fix what Studio names. Then run the JVM unit tests
(right-click app/src/test, Run) and expect green.

## OWNER H2: Enable Developer Options on the phone

Settings > About phone > tap "Build number" seven times.

## OWNER H3: Enable USB debugging

Settings > System > Developer options > USB debugging ON.

## OWNER H4: Connect the physical phone

USB cable to the PC; on the phone choose File transfer/Android Auto
mode if asked. The phone must be on the official ARCore supported
devices list (check it for your exact model).

## OWNER H5: Accept the RSA debugging prompt

The phone shows "Allow USB debugging?" with the PC's fingerprint:
check "Always allow" and accept.

## OWNER H6: Verify the device is visible

In Android Studio's device dropdown, or in a terminal:
`adb devices` must list the phone as "device" (not "unauthorized").

## OWNER H7: Run BuilderSim Capture

Press Run with the phone selected. Grant camera permission. If Play
Services for AR is missing the app offers the install honestly. In
Settings enter your server URL and a bsd_ credential from
/admin/devices (the server must be reachable from the phone: same
network, use your PC's LAN address, not 127.0.0.1).

## OWNER H8: Confirm ARCore support

The home screen must reach "Measure for a job" (not the unsupported
state). Record your device model and Android version.

## OWNER H9: Confirm Depth support

On opening a measurement, the app states honestly whether the Depth
API is active. Record YES/NO; without depth, hits are labeled LOW
confidence and that is correct behavior, not a defect.

## OWNER H10: Measure reference geometry first

Pick 3+ real spans (a doorway width, a wall length, a counter edge).
Measure each with a TAPE or LASER and write the numbers down BEFORE
using the phone.

## OWNER H11: Capture the same geometry with the app

Reticle on point A, Set point; reticle on B, Set point; read the span.

## OWNER H12: Submit to BuilderSim

Review screen: confirm/edit/exclude, then Send. Expect the honest
uploaded/idempotent/error message, never fake success.

## OWNER H13: Verify persistence

In BuilderSim, the job's measure page must show every span UNVERIFIED
with method arcore_depth and the confidence the phone reported.
Confirm one, correct one; restart the server; everything survives.

## OWNER H14: Repeat at least 3 times

Same spans, three separate captures. Each upload creates its own
session; re-sending the same capture must idempotently replay, never
duplicate.

## OWNER H15: Record reference vs ARCore error

Fill the accuracy log (device, Android/ARCore versions, depth YES/NO,
measurement id, reference method and value, ARCore value, run number,
timestamp, notes); export CSV via AccuracyLog.toCsv. Real numbers
only; "unusable" is a valid honest entry.

## OWNER H16: Declaration

Declare one of: ACCEPT ("Android ARCore capture PHYSICALLY ACCEPTED",
optionally with caveats) / NEEDS MORE TESTING (say what) / REJECT
(say why). Until you declare, every document keeps saying OWNER
DEVICE REQUIRED.

## Acceptance threshold: OWNER DECISION REQUIRED

No pass/fail threshold is built into the software or this runbook.
Candidate policies to choose from (or replace) when you have real
data: (a) absolute: every span within 1 inch of reference; (b)
relative: within 2 percent of reference; (c) tiered: accept depth-hit
spans within 1 inch and plane-hit spans within 2 inches, else the app
is a rough-draft tool whose values always get corrected. Pick after
H15, not before.
