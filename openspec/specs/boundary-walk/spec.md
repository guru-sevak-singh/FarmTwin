# boundary-walk Specification

## Purpose

Turns a boundary walked with the phone into an accurate, valid polygon, built on the server from the walk's own clean GPS points, while keeping the raw walk forever. Walk points are ordinary GPS points tagged with a `walk_id` (see gps-ingestion), checked against a walking-speed limit (see gps-quality).

## Requirements

### Requirement: Finishing a walk
`POST /api/device/walks/{walk_id}/finish` SHALL accept the device token of the phone that recorded the walk, and a body `{"point_count": n}`. Like every device endpoint, it SHALL NOT accept the admin token. It SHALL succeed only when exactly n points with that walk_id from that device are stored. Fewer points SHALL return 409 `walk_incomplete`, with the stored and expected counts. Finishing an already-finished walk SHALL return the same result.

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
