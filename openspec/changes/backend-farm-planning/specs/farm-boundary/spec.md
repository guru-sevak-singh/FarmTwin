# Spec Delta

## Purpose

Keeps the farm and its outer boundary, recorded by walking it. Every version is kept, so plans can always be checked against the boundary they were made with.

## ADDED Requirements

### Requirement: One farm
The system SHALL hold one farm with a name and a time zone (default `Asia/Kolkata`). `PUT /api/farm` (device or admin token) SHALL create or update it, and `GET /api/farm` (device or admin token) SHALL return it with its current boundary.

#### Scenario: Create the farm
- **WHEN** `PUT /api/farm` is sent with name "Home farm"
- **THEN** the farm exists with time zone Asia/Kolkata and no boundary yet

### Requirement: Boundary versions from walks
`POST /api/farm/boundaries` with `{"id": <client UUID>, "walk_id": W}` SHALL add a new boundary version built from the finished walk W. The newest version is current. Versions SHALL never be changed or deleted. Repeating a request with the same id SHALL return the existing version.

#### Scenario: Re-walk the farm
- **GIVEN** the farm has boundary version 1
- **WHEN** a new walk is submitted as a boundary
- **THEN** version 2 becomes current
- **AND** version 1 is still returned by `GET /api/farm/boundaries`

#### Scenario: Unfinished walk
- **WHEN** a boundary is submitted with a walk that has not been finished successfully
- **THEN** the response is 409 walk_not_finished

### Requirement: Boundary listing
`GET /api/farm/boundaries` SHALL list every version with its number, created time (UTC), source walk, GeoJSON polygon and area, newest first.

#### Scenario: History of the farm outline
- **GIVEN** the farm was walked 3 times
- **WHEN** the boundaries are listed
- **THEN** 3 versions are returned, numbered 3, 2, 1
