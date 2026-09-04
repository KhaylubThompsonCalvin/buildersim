# Device Capture Contract v1

The versioned wire contract between Manors.ai BuilderSim and native
measurement capture clients (RoomPlan, ARCore, laser, RGB depth, or any
future device). Contract fixtures exercising it live in
`tests/fixtures/device_contract/` and run in the automated suite.

## Versioning

The version is in the URL (`/api/device/v1/`) and echoed in every success
response as `"contract": "device-capture/v1"`. Breaking changes get a new
URL version; v1 responses will never remove fields. No negotiation
handshake exists yet; a client targets one version.

## Authentication

`Authorization: Bearer bsd_<credential_id>.<secret>`

- Issued by the admin at /admin/devices; shown exactly once.
- Scope: measurement ingestion only. The credential is never a login.
- Missing/malformed/unknown/revoked/expired credentials: HTTP 401 with a
  generic body (no enumeration). Wrong scope: 403. Rate limited: 429.

## Endpoints

### GET /api/device/v1/jobs (added on the native-client branch)

Job selection for capture clients: same bearer credential and scope
(choosing WHERE to ingest is part of ingesting; no new scope exists).
Response: `{"contract": "device-capture/v1", "jobs": [{"slug", "name",
"status"}]}`: those three fields only; a device can never read
measurements, estimates, customers, or prices.

### Ingestion endpoint

```
POST /api/device/v1/jobs/<job_public_id>/measurements
Content-Type: application/json
```

### Request schema (strict; unknown fields are rejected)

```json
{
  "provider_id": "external-fixture",
  "client_ref": "scan-3f9a-...-uuid",
  "device_info": "iPhone 16 Pro, iOS 19.2",
  "measurements": [
    {
      "key": "wall_a.length",
      "label": "Wall A - length",
      "value": "12.06",
      "unit": "ft",
      "method": "lidar_roomplan",
      "confidence": "high"
    }
  ]
}
```

- `provider_id` (required): a registered provider id. Simulated/dev
  providers are rejected when the server runs in production.
  The REAL native iOS client uses `ios-roomplan` (registered
  non-simulated, so it works in production; the server cannot run it,
  only receive from it). `external-fixture` remains the dev-only
  contract fixture provider.
- `client_ref` (optional, max 128): idempotency key. Retrying the same
  submission returns the ORIGINAL capture session with
  `idempotent_replay: true` and duplicates nothing. Use the capture's
  own UUID.
- `device_info` (optional, max 255): free-text device description.
- `measurements` (required, 1..50 items). Per item:
  - `label` (required, max 255): human name of what was measured.
  - `value` (required): DECIMAL AS A STRING, positive, plausible
    (0 < value < 100000). Never send floats you would not defend.
  - `unit` (required): one of `ft, in, sf, lf, m, cm`.
  - `key` (optional, max 64): stable identity for the dimension
    (resubmission with the same key updates the unverified row; keys the
    contractor has confirmed/corrected are NEVER overwritten).
  - `method` (optional): one of `manual, laser, lidar_roomplan,
    arcore_depth, rgb_metric_depth, imported_plan`; defaults to the
    provider's primary method.
  - `confidence` (optional): `high, medium, low`; default medium. Be
    honest: camera-derived values should rarely claim high.
  - No other fields exist. Extra fields fail the whole request (400).

### Response schema

201 (created) or 200 (idempotent replay):

```json
{
  "contract": "device-capture/v1",
  "session": "1f0c9a...32hex",
  "status": "completed",
  "accepted": 2,
  "idempotent_replay": false,
  "credential": "credential-public-id",
  "note": "Measurements are unverified evidence until confirmed..."
}
```

Errors: `{"error": "<message>"}` with 400 (validation, named and safe),
401 (credential), 403 (scope), 404 (job), 429 (rate limit).

## Capture session lifecycle

Each accepted submission creates one capture session recording provider,
device_info, timestamps, accepted count, and honest status; failed
validation creates nothing for API submissions. Sessions are visible to
the admin at /admin/measurement-providers.

## Verification state

EVERYTHING a device submits lands `unverified`. The contractor confirms
or corrects on the measure page; only then can a value feed an estimate.
A device cannot confirm, read, or delete anything.

## Reference fixtures

`tests/fixtures/device_contract/` holds one canonical submission per
future provider type: `roomplan.json`, `arcore.json`, `laser.json`,
`rgb_depth.json`. They are CONTRACT FIXTURES ONLY: shaped like real
bridge output, exercised by tests against the live endpoint, and never a
claim that physical capture happened.
