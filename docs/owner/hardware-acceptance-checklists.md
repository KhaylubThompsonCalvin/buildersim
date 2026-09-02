# Owner Hardware Acceptance Checklists (Measurement Capture)

Status: SOFTWARE CONTRACT COMPLETE (device-capture/v1, credentialed
ingestion API, fixtures, 20 adversarial API tests, all green as of
2026-09-02). PHYSICAL DEVICE ACCEPTANCE PENDING: every checklist below
needs real hardware in your hands (OWNER DEVICE REQUIRED). No device
result below is claimed or invented; each box starts unchecked.

Common preconditions for every device: a device credential created at
/admin/devices (the bsd_ secret is shown exactly once), the app
reachable from the device, and a test job to ingest into. Every
ingested measurement lands UNVERIFIED and must be confirmed by you
before it can feed an estimate; that gate is the product working, not
a failure.

## A. Apple RoomPlan / LiDAR (iPhone Pro or iPad Pro with LiDAR)

- [ ] Native client built with the RoomPlan capture flow (needs a Mac
      with Xcode and an Apple developer setup; none exist yet).
- [ ] Scan a real room; client posts device-capture/v1 payloads with
      the bearer credential.
- [ ] Measurements appear on the job as unverified with provider and
      confidence recorded.
- [ ] Replay of the same capture is idempotent (no duplicates).
- [ ] Revoking the credential makes the device's next post fail with a
      generic 401.
- [ ] You confirm/correct values and they feed an estimate.

## B. Android ARCore Depth

- [ ] Native client using ARCore Depth on a supported Android phone.
- [ ] Same six checks as RoomPlan (post, unverified, idempotent,
      revoke, confirm, estimate).
- [ ] Note observed accuracy vs a tape measure on at least 3 spans;
      record real numbers only.

## C. Bluetooth laser / manual entry

- [ ] Laser distance measurer paired to a phone or entered manually.
- [ ] Values posted (or typed into Measure) carry method and source
      honestly (laser vs manual).
- [ ] A deliberately wrong value is corrected through the confirm
      screen and the correction becomes the value of record.

## D. RGB metric depth (research fallback path)

- [ ] Treat as research only: capture with a plain camera pipeline,
      compare against tape-measured truth, and RECORD THE ERROR
      honestly before ever trusting it.
- [ ] No RGB-depth value reaches an estimate without your explicit
      confirmation (the trust gate already enforces this).

When any checklist is fully checked with real hardware, record the
date and device model next to it. Until then this file stays PENDING.
