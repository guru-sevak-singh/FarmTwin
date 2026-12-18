# gps-ingestion Specification

## Purpose

Accepts raw GPS points from devices in batches, stores each point exactly once and exactly as sent, and guarantees that delayed or repeated uploads (after days offline) never duplicate, lose or reorder data.

## Requirements

### Requirement: Batch point upload endpoint
The system SHALL accept `POST /api/device/points` with a device token and a JSON body `{"points": [...]}` holding 1 to 500 points. The device SHALL be identified from the token only, never from the request body.

#### Scenario: Upload a batch
- **WHEN** a device uploads 200 valid, new points
- **THEN** the response is 200 with all 200 IDs listed under `accepted`
- **AND** the points are stored against that device

#### Scenario: Batch too large
- **WHEN** a device uploads 501 points in one request
- **THEN** the response is 413 with error code `batch_too_large`
- **AND** none of the points are stored

### Requirement: Point payload
Each point SHALL contain:
- `id` (client-generated UUID)
- `recorded_at` (ISO-8601 with an explicit UTC offset)
- `lat` (−90..90) and `lon` (−180..180), WGS84 degrees

Each point MAY contain:
- `altitude_m`, `accuracy_m` (horizontal, ≥0), `vertical_accuracy_m`
- `speed_mps` (≥0), `bearing_deg` (0..<360), `battery_pct` (0..100)
- `provider` (text)

Unknown fields SHALL be ignored.

#### Scenario: Optional fields absent
- **WHEN** a point has only id, recorded_at, lat and lon
- **THEN** it is accepted and the missing values are stored as null

#### Scenario: Timestamp without offset
- **WHEN** a point's recorded_at is "2026-12-01T10:00:00", with no offset
- **THEN** that point is rejected with reason `recorded_at_no_timezone`

### Requirement: Per-point validation
Invalid points SHALL be rejected individually, with a reason in the response. Valid points in the same batch SHALL still be stored. Rejection SHALL be limited to values that cannot be stored meaningfully: a bad UUID, a missing required field, out-of-range values or a timestamp without an offset. Plausibility problems SHALL be flagged instead (see gps-quality).

#### Scenario: Mixed batch
- **WHEN** a batch holds 9 valid points and 1 point with lat 123.0
- **THEN** the 9 points are accepted
- **AND** the bad point is listed under `rejected` with reason `lat_out_of_range`

### Requirement: Idempotent storage by point UUID
A point ID SHALL be stored at most once. Re-sending an identical point SHALL succeed and be reported under `duplicates`, without creating a new record or changing the stored one. Re-sending an existing ID with different values SHALL keep the original, report the point under `conflicts`, and log the conflict.

#### Scenario: Same batch sent twice
- **GIVEN** a batch of 100 points was stored, but the response was lost
- **WHEN** the device re-sends the same batch
- **THEN** the response lists all 100 under `duplicates`
- **AND** the database still holds exactly 100 of those points

#### Scenario: Same ID with different content
- **WHEN** a point arrives whose ID exists but whose lat differs
- **THEN** the stored point is unchanged
- **AND** the ID is listed under `conflicts`

### Requirement: Upload response contract
The 200 response SHALL be `{"accepted": [ids], "duplicates": [ids], "conflicts": [ids], "rejected": [{"id", "reason"}], "server_time": <UTC>}`. Each submitted point SHALL appear in exactly one list. A device MAY treat `accepted` and `duplicates` as safely synced.

#### Scenario: Every point accounted for
- **WHEN** a batch of N points is uploaded
- **THEN** the four lists together contain exactly N entries

### Requirement: Raw data is immutable and never deleted
Stored point values SHALL never be modified or deleted by any API, quality check or recomputation. The server SHALL record `received_at` (server UTC time) when the point is first stored.

#### Scenario: Quality recheck leaves raw values intact
- **WHEN** quality thresholds change and flags are recomputed
- **THEN** every stored point's raw fields and received_at are byte-for-byte unchanged

### Requirement: Late and out-of-order arrival
Points SHALL be accepted however old their recorded_at is and in any arrival order. Every query and live-feed ordering SHALL use recorded_at, never received_at. Ties SHALL be broken by point ID.

#### Scenario: Two days offline
- **GIVEN** a device recorded 30,000 points over 2 days without connectivity
- **WHEN** it uploads them in batches, some batches retried and in arbitrary order
- **THEN** exactly 30,000 points are stored, with no duplicates
- **AND** the device's history returns them in recorded_at order

### Requirement: Optional walk ID on points
A point MAY contain `walk_id`, a client-generated UUID naming the boundary walk it was recorded during (see boundary-walk). It is a known optional field, not an unknown one: it SHALL be stored with the point as part of its raw data. Points without it SHALL be stored exactly as before.

#### Scenario: Walk points uploaded
- **WHEN** the phone uploads 120 points that all have walk_id W
- **THEN** all 120 are stored with walk_id W

#### Scenario: Old clients unaffected
- **WHEN** a point arrives without walk_id
- **THEN** it is stored exactly as before, with no walk

### Requirement: Invalid walk ID rejected per point
A point whose `walk_id` is present but not a UUID SHALL be rejected individually with reason `walk_id_invalid`. Valid points in the same batch SHALL still be stored.

#### Scenario: Bad walk ID
- **WHEN** a batch holds 9 valid points and 1 point with walk_id "abc"
- **THEN** the 9 points are accepted
- **AND** the bad point is listed under `rejected` with reason `walk_id_invalid`
