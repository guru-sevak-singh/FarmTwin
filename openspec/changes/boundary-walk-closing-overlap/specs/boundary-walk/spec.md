## MODIFIED Requirements

### Requirement: Self-crossing walks rejected
A walk whose ring crosses itself SHALL be rejected with 422 `walk_self_intersecting`, including the approximate location (lat, lon) of a crossing. The server SHALL NOT silently repair the shape. The one exception is a closing overlap (see "Closing overlap trimmed"): it is trimmed and reported in the finish result, not refused.

#### Scenario: Figure-eight walk
- **WHEN** a walker's path crosses over itself and the walk is finished
- **THEN** the response is 422 walk_self_intersecting with a crossing location
- **AND** the walk's raw points remain stored

### Requirement: Finish result
A successful finish SHALL return the walk ID, the polygon as GeoJSON (WGS84 longitude/latitude), its area (see area-units), and the counts of total, clean and flagged points. It SHALL also return `closing_overlap`: `null` if nothing was trimmed, otherwise the number of points left out and the metres of path cut at the start and at the end. The walk SHALL stay linked to every boundary created from it.

#### Scenario: Result shown on the phone
- **WHEN** a walk finishes successfully
- **THEN** the response includes the GeoJSON polygon, the area in m², hectares, acres and killa, and the point counts

#### Scenario: Nothing trimmed
- **WHEN** a walk that never crosses itself finishes
- **THEN** `closing_overlap` is null

## ADDED Requirements

### Requirement: Closing overlap trimmed
When a ring's crossings all lie where the first 10 m of the walked path meets the last 10 m, the server SHALL cut the ring at a crossing there, leave out the overshoot before and after it, and build the polygon from the rest, starting and ending at the crossing point. If the trimmed ring is valid, the walk SHALL be accepted. Otherwise it SHALL be refused with walk_self_intersecting.

#### Scenario: Walker steps past the start
- **GIVEN** a walk around a 100 m × 100 m field whose last 3 m run past the starting point, across its first metres
- **WHEN** the walk is finished
- **THEN** it succeeds, its area is within ±1% of 10,000 m², and `closing_overlap` reports the points left out and the metres cut at each end

#### Scenario: Crossing far from the start
- **GIVEN** a walk whose closing piece crosses the path 30 m along from the start
- **WHEN** the walk is finished
- **THEN** the response is 422 walk_self_intersecting with that crossing's location

#### Scenario: Overlap at the start and a crossing elsewhere
- **GIVEN** a walk that steps past its start and also crosses itself in the middle of the field
- **WHEN** the walk is finished
- **THEN** the response is 422 walk_self_intersecting

#### Scenario: Raw points kept
- **WHEN** a walk is accepted after a closing overlap is trimmed
- **THEN** every one of its raw points stays stored, and the point counts in the result count all of them
