# Spec Delta

## Purpose

Turns a boundary walked with the phone into an accurate, valid polygon, built on the server from the walk's own clean GPS points, while keeping the raw walk forever.

## ADDED Requirements

### Requirement: Points carry an optional walk ID
A point in `POST /api/device/points` MAY include `walk_id` (a client-generated UUID). It SHALL be stored with the point as part of the raw data. Points without it are unaffected. A `walk_id` that is not a UUID SHALL reject that point with reason `walk_id_invalid`.

#### Scenario: Walk points uploaded
- **WHEN** the phone uploads 120 points that all have walk_id W
- **THEN** all 120 are stored with walk_id W

#### Scenario: Old clients unaffected
- **WHEN** a point arrives without walk_id
- **THEN** it is stored exactly as before, with no walk

### Requirement: Walking speed limit for walk points
For a jump check that ends at a point with a walk_id, the speed limit SHALL be the walk speed limit (default 15 km/h, configurable with the admin command) instead of a machine's limit.

#### Scenario: GPS spike during a walk
- **GIVEN** a walker moving at 5 km/h
- **WHEN** one walk point jumps 40 m sideways and the next point returns
- **THEN** that point is flagged impossible_jump, even if the device is assigned to a 40 km/h tractor

### Requirement: Finishing a walk
`POST /api/walks/{walk_id}/finish` SHALL accept a device or admin token and a body `{"point_count": n}`. It SHALL succeed only when exactly n points with that walk_id from that device are stored. Fewer points SHALL return 409 `walk_incomplete`, with the stored and expected counts. Finishing an already-finished walk SHALL return the same result.

#### Scenario: Phone finishes before its points are synced
- **GIVEN** the phone recorded 300 walk points but only 200 have been uploaded
- **WHEN** it finishes the walk with point_count 300
- **THEN** the response is 409 walk_incomplete with stored 200 and expected 300
- **AND** after the remaining 100 points are uploaded, finishing succeeds

#### Scenario: Finish retried
- **WHEN** a successful finish request is sent again
- **THEN** the response is identical, and no second polygon is created

### Requirement: Polygon built from clean points
The walk polygon SHALL be the ring of the walk's points that have no quality flags, in recorded_at order, closed back to the first point. A walk SHALL be rejected with 422 `walk_too_small` if fewer than 4 distinct clean points remain, or if the area is under 10 m².

#### Scenario: Spikes excluded from the shape
- **GIVEN** a walk of a 100 m × 100 m field with 2 spike points flagged impossible_jump
- **WHEN** the walk is finished
- **THEN** the polygon uses only the clean points, and its area is within ±5% of 10,000 m²

#### Scenario: Too few points
- **WHEN** a walk with only 3 clean points is finished
- **THEN** the response is 422 walk_too_small

### Requirement: Self-crossing walks rejected
A walk whose ring crosses itself SHALL be rejected with 422 `walk_self_intersecting`, including the approximate location (lat, lon) of a crossing. The server SHALL NOT silently repair the shape.

#### Scenario: Figure-eight walk
- **WHEN** a walker's path crosses over itself and the walk is finished
- **THEN** the response is 422 walk_self_intersecting with a crossing location
- **AND** the walk's raw points remain stored

### Requirement: Finish result
A successful finish SHALL return the walk ID, the polygon as GeoJSON (WGS84 longitude/latitude), its area (see area-units), and the counts of total, clean and flagged points. The walk SHALL stay linked to every boundary created from it.

#### Scenario: Result shown on the phone
- **WHEN** a walk finishes successfully
- **THEN** the response includes the GeoJSON polygon, the area in m², hectares, acres and killa, and the point counts
