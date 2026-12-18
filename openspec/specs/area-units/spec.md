# area-units Specification

## Purpose

Computes every area from boundaries on the WGS84 ellipsoid and shows it in the units farmers use, including a region-specific bigha that is shown only once its size has been configured.

## Requirements

### Requirement: Geodesic areas from boundaries
The areas of farm boundaries, walks and sections SHALL be computed from their polygons on the WGS84 ellipsoid and stored in square metres. No API SHALL accept a hand-typed area.

#### Scenario: Known square
- **GIVEN** a polygon with geodesic sides of 100 m and right angles
- **WHEN** its area is computed
- **THEN** it is 10,000 m² ± 1 m²

### Requirement: Share of the farm
A section's share SHALL be its area divided by the area of its plan's farm boundary version, × 100, and SHALL be computed when requested, never stored.

#### Scenario: Quarter of the farm
- **GIVEN** a 4-acre farm boundary and a 1-acre section
- **THEN** the section's share is 25.0%

### Requirement: Display units
Every area in the API SHALL be given as an object with `m2`, `hectares`, `acres` and `killa` (1 killa = 1 acre = 4,046.8564224 m²). It SHALL include `bigha` only when a bigha size in m² has been configured with the admin command. `GET /api/units` SHALL list the units with their sizes in m².

#### Scenario: Bigha not configured
- **WHEN** no bigha size is set
- **THEN** areas have no bigha field, and GET /api/units does not list bigha

#### Scenario: Bigha configured
- **GIVEN** the admin sets a bigha of 2,529.29 m²
- **WHEN** a 10,117.16 m² section is read
- **THEN** its area shows bigha 4.0
