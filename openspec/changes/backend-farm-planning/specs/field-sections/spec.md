# Spec Delta

## Purpose

Defines the sections of a season plan (each a walked boundary with a crop and a purpose) and enforces their geometry rules: inside the farm, never overlapping, sharing edges exactly.

## ADDED Requirements

### Requirement: Add a section from a walk
`POST /api/plans/{plan_id}/sections` (device or admin token) SHALL create a section from:
- `id` (client UUID) and an optional `name`
- `crop` (free text) and `purpose`: cash_crop, animal_fodder, household_vegetables or other
- `walk_id`, a finished walk, which provides the boundary

A repeated id SHALL return the existing section.

#### Scenario: Add a wheat section
- **WHEN** a section "North" with crop "wheat", purpose cash_crop and a finished walk is added
- **THEN** it is stored with that boundary and its computed area

#### Scenario: Unknown purpose
- **WHEN** purpose is "orchard"
- **THEN** the response is 422 invalid_purpose

### Requirement: Snap to existing edges
Before validation, each vertex of a new or replaced section boundary within the snap distance (default 4 m, configurable) of an edge of the plan's farm boundary version, or of another active section in the plan, SHALL be moved onto that edge. Then any overlap with those sections, and any part outside the farm, that is thinner than the snap distance SHALL be trimmed. The raw walk SHALL stay unchanged.

#### Scenario: Neighbouring sections share a bund
- **GIVEN** section A exists, and section B is walked along A's east edge, its points 2–3 m off A's edge
- **WHEN** B is added
- **THEN** B's west edge lies on A's east edge, with no overlap and no gap wider than 0.1 m

#### Scenario: Deep overlap is not trimmed
- **WHEN** a new section reaches 15 m into an existing section, with a 4 m snap distance
- **THEN** it is rejected with section_overlap, not trimmed

### Requirement: Sections stay inside the farm
After snapping, a section SHALL lie inside its plan's farm boundary version. Otherwise it SHALL be rejected with 422 `section_outside_farm`, giving the area outside in m².

#### Scenario: Walk strays outside the farm
- **WHEN** a section's boundary extends 20 m past the farm boundary
- **THEN** the response is 422 section_outside_farm with the area outside

### Requirement: Sections never overlap within a plan
After snapping, a section SHALL NOT overlap any other active section of the same plan; touching along edges is allowed. An overlap SHALL be rejected with 422 `section_overlap`, giving the conflicting section IDs and the overlap area in m². Sections of different plans may overlap.

#### Scenario: Overlapping sections
- **WHEN** a section overlaps an existing section of the same plan by 150 m²
- **THEN** the response is 422 section_overlap naming that section, with an overlap of about 150 m²

#### Scenario: Same land in another plan
- **WHEN** a section in plan Q covers the same land as a section in plan P
- **THEN** it is accepted

### Requirement: Edit, re-walk and remove sections
`PATCH /api/sections/{id}` SHALL change name, crop or purpose. `PUT /api/sections/{id}/boundary` with `{"id", "walk_id"}` SHALL replace the boundary, with the same snapping and validation, and keep earlier boundaries in the section's history. `POST /api/sections/{id}/remove` SHALL mark the section removed. Removed sections, their boundaries and their events SHALL be kept and readable.

#### Scenario: Re-walk a section
- **WHEN** section S's boundary is replaced by a new walk
- **THEN** S has the new boundary and area
- **AND** the old boundary is listed in S's boundary history

#### Scenario: Removed section frees its land
- **GIVEN** section S is removed
- **WHEN** a new section is added over S's land in the same plan
- **THEN** it is accepted
