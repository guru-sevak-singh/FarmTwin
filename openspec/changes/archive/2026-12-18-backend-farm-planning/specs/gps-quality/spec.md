# Spec Delta

## Purpose

Uses a walking-speed limit for points recorded during a boundary walk, so spikes in a walk are caught even when the phone is assigned to a fast machine.

## MODIFIED Requirements

### Requirement: Speed limit selection
The speed limit for a pair of points SHALL be chosen by the later point of the pair:
- if it has a `walk_id`, the walk speed limit (default 15 km/h);
- otherwise, the max speed of the machine the device was assigned to at that point;
- if no machine is assigned, or the machine has no max speed, the default limit (default 40 km/h).

#### Scenario: Machine limit used
- **GIVEN** device D is on a machine with max speed 30 km/h
- **WHEN** consecutive points imply 35 km/h and return
- **THEN** the run is flagged `impossible_jump`

#### Scenario: GPS spike during a walk
- **GIVEN** a walker moving at 5 km/h, on a device assigned to a 40 km/h tractor
- **WHEN** one walk point jumps 40 m sideways and the next point returns
- **THEN** that point is flagged `impossible_jump`

### Requirement: Configurable thresholds with recomputation
The admin command SHALL show and set the accuracy threshold, default speed limit, walk speed limit, maximum spike run length N and future tolerance. Changing any of them, or a machine's max speed, or an assignment, SHALL recompute the affected flags.

#### Scenario: Loosen accuracy threshold
- **GIVEN** 50 points are flagged `low_accuracy` with accuracy 25 m and threshold 20 m
- **WHEN** the admin sets the threshold to 30 m
- **THEN** those 50 points lose the `low_accuracy` flag
- **AND** their raw values are unchanged

#### Scenario: Change the walk speed limit
- **WHEN** the admin sets the walk speed limit to 10 km/h
- **THEN** flags of points with a walk_id are recomputed with the new limit
