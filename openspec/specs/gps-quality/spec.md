# gps-quality Specification

## Purpose

Marks unreliable GPS points with quality flags instead of deleting them, using configurable thresholds, so clean tracks can be derived and re-derived from the untouched raw data.

## Requirements

### Requirement: Quality flags are derived, never destructive
Each stored point SHALL carry a set of zero or more quality flags: `low_accuracy`, `accuracy_unknown`, `impossible_jump` and `future_timestamp`. A point with no flags is clean. Flags SHALL be computed from raw data and settings, and SHALL be recomputable at any time without changing raw values.

#### Scenario: Flagged point kept
- **WHEN** a point is flagged `low_accuracy`
- **THEN** it is still stored and returned in raw history with its flags

### Requirement: Accuracy flag
A point SHALL be flagged `low_accuracy` when `accuracy_m` is greater than the accuracy threshold (default 20 m), and `accuracy_unknown` when `accuracy_m` is absent.

#### Scenario: Above threshold
- **GIVEN** the threshold is 20 m
- **WHEN** a point arrives with accuracy_m 35
- **THEN** it is flagged `low_accuracy`

#### Scenario: Exactly at threshold
- **WHEN** a point arrives with accuracy_m 20 and the threshold is 20 m
- **THEN** it is not flagged `low_accuracy`

### Requirement: Impossible-jump flag
Per device, in recorded_at order, the implied speed between two points SHALL be (distance − both accuracies, floored at 0) ÷ time apart. A run of 1 to N consecutive points (N default 5) SHALL be flagged `impossible_jump` when entering and leaving the run both exceed the speed limit. A sustained move with no return SHALL NOT be flagged.

#### Scenario: Single spike
- **GIVEN** a tractor's points A, B, C are 5 s apart, with B 300 m away from A and C, which are 10 m apart
- **WHEN** flags are computed
- **THEN** B is flagged `impossible_jump`, and A and C are not

#### Scenario: Short multipath excursion
- **WHEN** 3 consecutive points jump 200 m sideways and then return
- **THEN** all 3 are flagged `impossible_jump`

#### Scenario: Genuine relocation after a gap
- **GIVEN** the phone was switched off for 2 hours and moved 5 km
- **WHEN** the next points arrive
- **THEN** they are not flagged, because the move does not return

#### Scenario: Normal GPS jitter while parked
- **WHEN** a parked tractor's points wander 4 m apart, 1 s apart, with accuracy_m 5
- **THEN** no point is flagged `impossible_jump`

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

### Requirement: Future-timestamp flag
A point SHALL be flagged `future_timestamp` when its recorded_at is later than its received_at by more than the tolerance (default 300 s).

#### Scenario: Device clock ahead
- **WHEN** a point recorded_at is 2 hours after the server's received_at
- **THEN** it is flagged `future_timestamp`

### Requirement: Flags independent of arrival order
After every upload, each point's flags SHALL equal those computed as if all of the device's stored points had arrived in recorded_at order. Flags of the newest points MAY change when later points arrive.

#### Scenario: Out-of-order sync gives same result
- **GIVEN** the same set of points
- **WHEN** they are uploaded once in recorded_at order and once in shuffled batches
- **THEN** every point ends with identical flags in both cases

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
