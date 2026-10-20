# Native Measurement Completion Map (2026-09-06)

One glance at every capture track. Software claims are machine-tested;
every PHYSICAL box is human-only and starts unchecked. No accuracy
number exists anywhere until the owner measures one.

## ANDROID (ARCore Depth): the active track

Branch feat/native-measurement-android-arcore @ 9afbe58. Runbook:
native-measurement-android-physical-acceptance.md.

| Gate | What | Status |
| --- | --- | --- |
| H1 | Install Android Studio, open the project | ☐ OWNER |
| H2 | Gradle sync (accept version bumps) | ☐ OWNER |
| H3 | JVM tests green (app/src/test) | ☐ OWNER |
| H4 | App compiles | ☐ OWNER |
| H5 | Developer Options enabled on phone | ☐ OWNER |
| H6 | USB debugging enabled | ☐ OWNER |
| H7 | RSA debugging prompt accepted | ☐ OWNER |
| H8 | Device visible in Studio / adb devices | ☐ OWNER |
| H9 | ARCore support confirmed on device | ☐ OWNER |
| H10 | Depth support confirmed (YES/NO recorded) | ☐ OWNER |
| H11 | Reference spans measured with tape/laser FIRST | ☐ OWNER |
| H12 | Same spans captured with the phone | ☐ OWNER |
| H13 | Upload to BuilderSim succeeds honestly | ☐ OWNER |
| H14 | Persistence verified in the job (unverified, confirmable) | ☐ OWNER |
| H15 | Repeated 3x; accuracy log CSV filled with real numbers | ☐ OWNER |
| H16 | Owner declaration: ACCEPT / NEEDS MORE TESTING / REJECT | ☐ OWNER |

Acceptance threshold: none built in; OWNER DECISION REQUIRED after
H15 (candidate policies listed in the runbook).

## iOS (RoomPlan/LiDAR): blocked, not abandoned

Branch feat/native-measurement-ios-roomplan @ c4f2d75. Software
complete, backend contract tested, NEVER compiled. Requires: a Mac
with Xcode (blocking), then a LiDAR iPhone/iPad Pro. Physical gates
(H1-H5 in native-measurement-physical-acceptance.md) are DEFERRED
UNTIL MAC ACCESS; nothing about Apple signing is bypassable.

## LASER (Bluetooth distance measurer)

NOT STARTED. The contract already lists method `laser`; a client
would be a small future track after Android evidence exists.

## RGB METRIC DEPTH

RESEARCH ONLY / NOT STARTED. Policy stands: no RGB-depth value may
ever reach an estimate without explicit contractor confirmation, and
research must record real error against tape truth before any trust.

Rule in force: DO NOT START ANOTHER MAJOR HARDWARE FEATURE UNTIL
ANDROID BUILD OR DEVICE EVIDENCE EXISTS.
