# Spec Delta

## Purpose

Lets a point carry the ID of the boundary walk it was recorded during, without changing how any other point is stored.

## ADDED Requirements

### Requirement: Optional walk ID on points
A point MAY contain `walk_id`, a client-generated UUID naming the boundary walk it was recorded during (see boundary-walk). It is a known optional field, not an unknown one: it SHALL be stored with the point as part of its raw data. Points without it SHALL be stored exactly as before.

#### Scenario: Walk points uploaded
- **WHEN** the phone uploads 120 points that all have walk_id W
- **THEN** all 120 are stored with walk_id W

#### Scenario: Old clients unaffected
- **WHEN** a point arrives without walk_id
- **THEN** it is stored exactly as before, with no walk

### Requirement: Invalid walk ID rejected per point
A point whose `walk_id` is present but not a UUID SHALL be rejected individually with reason `walk_id_invalid`. Valid points in the same batch SHALL still be stored.

#### Scenario: Bad walk ID
- **WHEN** a batch holds 9 valid points and 1 point with walk_id "abc"
- **THEN** the 9 points are accepted
- **AND** the bad point is listed under `rejected` with reason `walk_id_invalid`
