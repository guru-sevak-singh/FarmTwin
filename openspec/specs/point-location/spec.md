# point-location Specification

## Purpose

Answers "where on the farm was this?": for any GPS point, the section or sections it was in, in each season plan that was active at the time it was recorded.

## Requirements

### Requirement: Active plans at a time
A plan SHALL be active at a UTC instant t when it is not archived, has a start date, and the date of t in the farm's time zone is on or after the start date and, if an end date is set, on or before it. Plans without a start date SHALL never be active.

#### Scenario: Late-night point in India
- **GIVEN** a plan starting 2026-11-01 (Asia/Kolkata)
- **WHEN** a point is recorded at 2026-10-31T19:00Z (00:30 on 1 Nov in India)
- **THEN** the plan is active for that point

### Requirement: Locate a point
`GET /api/locate` (admin token) SHALL accept either `point_id`, or `lat`, `lon` and `at` (UTC). It SHALL return:
- `in_farm`: whether the point lies inside the current farm boundary
- one entry per active plan whose non-removed section covers the point, with plan ID and name, section ID and name, crop and purpose

Boundaries SHALL count as inside. A point on a shared edge, or inside an overlap that is within the section tolerance (see field-sections), SHALL return both sections.

#### Scenario: Two overlapping plans
- **GIVEN** at time t, plans P and Q are both active and the point lies in P's section A and Q's section C
- **WHEN** the point is located
- **THEN** both (P, A) and (Q, C) are returned

#### Scenario: Outside every section
- **WHEN** a point lies on a farm path that is in no section
- **THEN** in_farm is true and no sections are returned

#### Scenario: Unknown point
- **WHEN** point_id does not exist
- **THEN** the response is 404 point_not_found
