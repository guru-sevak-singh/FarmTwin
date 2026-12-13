# track-history Specification

## Purpose

Lets the dashboard and analysis tools read where a device or machine was over any time range, as raw points or as a clean track, always in true recorded order.

## Requirements

### Requirement: Track query endpoint
`GET /api/history/points` SHALL require the admin token and take exactly one of `device_id` or `machine_id`, plus `from` and `to` (UTC, ISO-8601, half-open [from, to)). It SHALL also accept `clean` (default `false`), `limit` (default 10000, max 50000) and `cursor`. A range longer than 31 days SHALL be rejected with 422.

#### Scenario: Both selectors given
- **WHEN** a request includes both device_id and machine_id
- **THEN** the response is 422 with error code `one_selector_required`

#### Scenario: Range boundaries
- **GIVEN** points recorded at 10:00:00Z and 11:00:00Z
- **WHEN** querying from 10:00:00Z to 11:00:00Z
- **THEN** only the 10:00:00Z point is returned

### Requirement: Point fields in history
Each returned point SHALL include:
- id, device_id, and the machine_id derived at its recorded_at (or null)
- recorded_at and received_at, both UTC with a `Z` suffix
- all raw values exactly as uploaded
- its current flags
- `segment_start`

#### Scenario: Raw values preserved
- **WHEN** a point uploaded with lat 30.7333148 is returned
- **THEN** lat is 30.7333148 with no loss of precision

### Requirement: Ordering and pagination
Results SHALL be ordered by recorded_at, then by id. When more points remain, the response SHALL include a `next_cursor`. Following cursors until none is returned SHALL yield every point that matched when the first page was requested, each exactly once, even if new points arrive between pages.

#### Scenario: Paging through a long track
- **GIVEN** 25,000 matching points
- **WHEN** the client pages with limit 10000
- **THEN** it receives 3 pages totalling 25,000 unique points in order

### Requirement: Clean track
With `clean=true`, only points with no flags SHALL be returned. The clean track SHALL always be derived from current flags at query time.

#### Scenario: Clean excludes flagged points
- **GIVEN** a range with 100 points, 7 of them flagged
- **WHEN** querying with clean=true
- **THEN** 93 points are returned

### Requirement: Segment breaks
`segment_start` SHALL be true for the first point in the result, and for any point whose time gap from the previous returned point exceeds the segment gap setting (default 120 s, set via the admin command). Clients SHALL NOT draw a line across a segment start.

#### Scenario: Engine off for lunch
- **GIVEN** a clean track with a 45-minute gap at noon
- **WHEN** it is queried
- **THEN** the first point after the gap has segment_start true

### Requirement: Machine history
Querying by machine_id SHALL return points from each device only within the times that device was assigned to that machine.

#### Scenario: Phone moved between machines
- **GIVEN** device D was on tractor A in the morning and on cultivator B in the afternoon
- **WHEN** querying tractor A for the whole day
- **THEN** only D's morning points are returned

### Requirement: Device and latest-position overview
`GET /api/devices` SHALL list each device with its name, status, current machine, last recorded_at and last received_at. `GET /api/latest` SHALL return the latest clean point per device and its current machine.

#### Scenario: Dashboard initial load
- **WHEN** the dashboard calls GET /api/latest
- **THEN** it receives one most-recent clean point per device that has any clean point
