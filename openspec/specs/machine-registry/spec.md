# machine-registry Specification

## Purpose

Records the farm machines (tractor, cultivator, etc.) and the history of which device rode on which machine, so every GPS point can be attributed to the right machine at the time it was recorded.

## Requirements

### Requirement: Machines
The admin command SHALL create machines, each with a unique name, a type label (for example tractor, cultivator, harvester or other) and an optional maximum speed in km/h. Machines SHALL be listed via `GET /api/machines`, which requires the admin token.

#### Scenario: Create a machine
- **WHEN** the admin creates machine "Swaraj 855" of type "tractor" with max speed 35 km/h
- **THEN** the machine is stored and appears in `GET /api/machines` with its ID, name, type and max speed

#### Scenario: Duplicate name rejected
- **GIVEN** a machine named "Swaraj 855" exists
- **WHEN** the admin creates another machine with the same name
- **THEN** the command fails with a clear error and nothing is created

### Requirement: Time-ranged device assignments
The admin command SHALL assign a device to a machine from a start time (UTC; may be in the past) to an optional end time. An open assignment has no end time. Assignments SHALL be kept as history; ending one SHALL NOT remove it.

#### Scenario: Assign and later reassign
- **GIVEN** device D was assigned to machine A from 2026-11-01T00:00Z, with no end
- **WHEN** the admin ends that assignment at 2026-12-01T00:00Z and assigns D to machine B from the same instant
- **THEN** both assignments are stored and listed in order

### Requirement: No overlapping assignments
At any instant a device SHALL belong to at most one machine, and a machine SHALL have at most one device. An assignment that would overlap an existing one for the same device or machine SHALL be rejected with an error naming the conflicting assignment.

#### Scenario: Overlap for the same device
- **GIVEN** device D is assigned to machine A from 2026-11-01, with no end
- **WHEN** the admin assigns D to machine B from 2026-11-15
- **THEN** the command fails with an error naming the open assignment to A
- **AND** suggests ending it first

### Requirement: Point-to-machine attribution
The machine for a GPS point SHALL be the machine its device was assigned to at the point's `recorded_at` (start inclusive, end exclusive). A point with no matching assignment SHALL have no machine. Attribution SHALL be derived when queried, so changing assignments re-attributes points without modifying them.

#### Scenario: Attribution follows recorded time, not arrival
- **GIVEN** device D was on machine A until 2026-12-01T00:00Z and on machine B after it
- **WHEN** a point recorded at 2026-11-30T23:59Z arrives on 2026-12-02
- **THEN** the point is attributed to machine A

#### Scenario: Unassigned device
- **GIVEN** device D has no assignment covering time t
- **WHEN** a point from D recorded at t is queried
- **THEN** its machine is null and the point is still stored and returned in device history

### Requirement: Correcting a mistaken assignment
The admin command SHALL be able to delete an assignment that was entered by mistake, after an explicit confirmation. GPS points SHALL be unaffected and simply re-attributed by the attribution rule.

#### Scenario: Delete a wrong assignment
- **WHEN** the admin deletes assignment X and confirms
- **THEN** X no longer exists
- **AND** points previously attributed through X are now attributed by the remaining assignments, or to no machine
