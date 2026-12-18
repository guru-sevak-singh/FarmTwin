# field-sections Specification

## Purpose

Defines the sections of a season plan (each a walked boundary with a crop and a purpose) and enforces their geometry rules: inside the farm and not overlapping other sections, within a small configurable tolerance. Boundaries are stored exactly as walked; the server never moves or trims them.

## Requirements

### Requirement: Add a section from a walk
`POST /api/plans/{plan_id}/sections` (admin token) SHALL create a section from:
- `id` (client UUID) and an optional `name`
- `crop` (free text) and `purpose`: cash_crop, animal_fodder, household_vegetables or other
- `walk_id`, a finished walk, whose polygon becomes the section boundary unchanged

A repeated id SHALL return the existing section.

#### Scenario: Add a wheat section
- **WHEN** a section "North" with crop "wheat", purpose cash_crop and a finished walk is added
- **THEN** it is stored with that walk's polygon as its boundary, and its computed area

#### Scenario: Unknown purpose
- **WHEN** purpose is "orchard"
- **THEN** the response is 422 invalid_purpose

#### Scenario: Unfinished walk
- **WHEN** a section is added with a walk that has not been finished successfully
- **THEN** the response is 409 walk_not_finished

### Requirement: Section geometry tolerance
A region (an overlap between two sections, or a part of a section outside the farm) SHALL count as within tolerance when it is nowhere wider than the section tolerance (default 0.5 m, set with the admin command): no point of it is more than half the tolerance from its edge.

#### Scenario: Long thin strip versus short deep overlap
- **GIVEN** a 0.5 m tolerance
- **THEN** a 200 m long, 0.3 m wide overlap is within tolerance
- **AND** a 3 m long, 2 m deep overlap is not

### Requirement: Boundaries stored as walked
Regions within tolerance SHALL be accepted. The server SHALL store a section boundary exactly as its walk polygon, and SHALL NOT snap, trim or otherwise change it.

#### Scenario: Neighbour walked slightly into a section
- **GIVEN** section A exists, and section B is walked along A's east edge, reaching at most 0.3 m into A
- **WHEN** B is added with a 0.5 m tolerance
- **THEN** B is accepted, and both boundaries are stored as walked

#### Scenario: Shared bund walked a few metres apart
- **GIVEN** section A exists, and section B's walk of their shared bund runs 2–3 m inside A
- **WHEN** B is added with a 0.5 m tolerance
- **THEN** it is rejected with section_overlap, giving the overlap area

### Requirement: Sections stay inside the farm
A section SHALL lie inside its plan's farm boundary version, apart from regions within the section tolerance. Otherwise it SHALL be rejected with 422 `section_outside_farm`, giving the area outside in m².

#### Scenario: Walk strays outside the farm
- **WHEN** a section's boundary extends 20 m past the farm boundary
- **THEN** the response is 422 section_outside_farm with the area outside

### Requirement: Sections never overlap within a plan
A section SHALL NOT overlap any other active section of the same plan, apart from regions within the section tolerance; touching along edges is allowed. An overlap SHALL be rejected with 422 `section_overlap`, giving the conflicting section IDs and the overlap area in m². Sections of different plans may overlap.

#### Scenario: Overlapping sections
- **WHEN** a section overlaps an existing section of the same plan by 150 m²
- **THEN** the response is 422 section_overlap naming that section, with an overlap of about 150 m²

#### Scenario: Same land in another plan
- **WHEN** a section in plan Q covers the same land as a section in plan P
- **THEN** it is accepted

### Requirement: Edit, re-walk and remove sections
All of these SHALL require the admin token. `PATCH /api/sections/{id}` SHALL change name, crop or purpose. `PUT /api/sections/{id}/boundary` with `{"id", "walk_id"}` SHALL replace the boundary, with the same validation, and keep earlier boundaries in the section's history. `POST /api/sections/{id}/remove` SHALL mark the section removed. Removed sections, their boundaries and their events SHALL be kept and readable.

#### Scenario: Re-walk a section
- **WHEN** section S's boundary is replaced by a new walk
- **THEN** S has the new boundary and area
- **AND** the old boundary is listed in S's boundary history

#### Scenario: Removed section frees its land
- **GIVEN** section S is removed
- **WHEN** a new section is added over S's land in the same plan
- **THEN** it is accepted
