# season-planning Specification

## Purpose

Lets the farmer divide the farm per season into a plan of sections, created fresh or copied from any earlier plan, with no calendar assumptions built in.

## Requirements

### Requirement: Create a season plan
`POST /api/plans` (admin token) SHALL create a plan from:
- `id` (client UUID)
- `agricultural_year`: `YYYY-YY`, where YY is the last two digits of YYYY+1, e.g. `2026-27`
- `season_type`: rabi, kharif, zaid or other
- `name`
- optional `start_date` and `end_date` (calendar dates in the farm's time zone; end ≥ start)

The plan SHALL record the farm boundary version that was current at creation. A repeated id SHALL return the existing plan.

#### Scenario: New rabi plan
- **WHEN** a plan "Rabi wheat" for 2026-27, season rabi, with no dates is created
- **THEN** it exists with no sections and is linked to the current farm boundary version

#### Scenario: Bad agricultural year
- **WHEN** agricultural_year is "2026-28"
- **THEN** the response is 422 invalid_agricultural_year

#### Scenario: No farm boundary yet
- **WHEN** a plan is created before any farm boundary exists
- **THEN** the response is 409 no_farm_boundary

#### Scenario: Device token cannot write plans
- **WHEN** a plan is created with a device token instead of the admin token
- **THEN** the response is 401, as for every non-device endpoint (see api-access)

### Requirement: No calendar assumptions
The system SHALL NOT derive or require season dates, financial years or working hours. Any number of plans may exist per agricultural year and season type, and plans may overlap in time.

#### Scenario: Two overlapping plans
- **WHEN** two kharif plans for 2026-27 have overlapping date ranges
- **THEN** both are accepted

### Requirement: Copy a plan
`POST /api/plans/{source_id}/copy` SHALL create a new plan (client `id`, year, season type, name, optional dates) holding a copy of each section of the source that has not been removed: boundary, name, crop and purpose. Status events SHALL NOT be copied, and copied sections start with none. The source plan and its sections SHALL NOT change. The copy SHALL use the source plan's farm boundary version. A repeated request SHALL return the same plan with the same section IDs.

#### Scenario: Copy last season
- **GIVEN** plan P (2025-26 rabi) has 4 sections with status histories
- **WHEN** P is copied as "Rabi 2026-27"
- **THEN** the new plan has 4 sections with the same boundaries, crops and purposes, and no status events
- **AND** P, its sections and their events are unchanged

#### Scenario: Copy is editable
- **WHEN** a section of the copied plan gets a new crop
- **THEN** the matching section in the source plan keeps its old crop

### Requirement: Edit and archive plans
`PATCH /api/plans/{id}` SHALL change name, agricultural year, season type, dates or `archived`. Plans SHALL never be deleted. Archived plans SHALL be hidden from `GET /api/plans` unless `include_archived=true` is given, and they stay readable.

#### Scenario: Archive an old plan
- **WHEN** plan P is archived
- **THEN** GET /api/plans no longer lists it
- **AND** GET /api/plans/{P} still returns it with all sections and events

### Requirement: Read plans
`GET /api/plans` SHALL list plans (newest first, filterable by agricultural_year). `GET /api/plans/{id}` SHALL return the plan with each section's boundary, crop, purpose, area, share of farm and current status.

#### Scenario: Plan overview
- **WHEN** a plan with 3 sections is requested
- **THEN** each section shows its area in every configured unit, its percentage of the farm and its current status
