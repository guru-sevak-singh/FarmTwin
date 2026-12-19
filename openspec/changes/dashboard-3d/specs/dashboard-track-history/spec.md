# Spec Delta

## Purpose

Lets the user see where a machine or device was during any chosen period, complete and in true recorded order, with gaps and doubtful points shown as what they are.

## ADDED Requirements

### Requirement: Choose a track
The user SHALL be able to choose one machine or one device and a start and end date and time. Times SHALL be entered and shown in the farm's time zone, with the zone named. The default SHALL be today from midnight. A range over 31 days, or one that does not end after it starts, SHALL be refused with a reason before anything is requested.

#### Scenario: A day in India
- **GIVEN** the farm's time zone is Asia/Kolkata and the computer is set to another zone
- **WHEN** the user chooses 19 Dec 2026 00:00 to 20 Dec 2026 00:00
- **THEN** the request covers 2026-12-18T18:30:00Z to 2026-12-19T18:30:00Z

#### Scenario: Too long
- **WHEN** the user chooses a range of 40 days
- **THEN** the dashboard says the limit is 31 days and sends no request

### Requirement: Load the whole track
The dashboard SHALL load every page of the result and show progress. It SHALL NOT present a partly loaded track as complete, and the user SHALL be able to cancel. A range with no points SHALL be reported as empty.

#### Scenario: Long track
- **GIVEN** 25,000 matching points
- **WHEN** the track is loaded
- **THEN** all 25,000 are shown once each, with the count

#### Scenario: Failure part way
- **WHEN** the server becomes unreachable after the first page
- **THEN** the track is marked incomplete and the user can retry

### Requirement: Clean and raw views
The clean track SHALL be shown by default. The user SHALL be able to switch to every raw point, where flagged points are marked differently from clean ones. The number of points shown SHALL always be visible.

#### Scenario: Flagged points
- **GIVEN** a range with 100 points, 7 of them flagged
- **WHEN** the user switches from clean to raw
- **THEN** the count changes from 93 to 100 and the 7 flagged points are marked

### Requirement: Gaps stay gaps
The dashboard SHALL NOT draw a line into a point that the server marks as a segment start.

#### Scenario: Lunch break
- **GIVEN** a track with a 45-minute gap at noon
- **WHEN** it is shown
- **THEN** it is drawn as two separate lines

### Requirement: Point details
Selecting a track point SHALL show its recorded time in the farm's time zone, latitude and longitude, accuracy, speed, its flags, and the sections it was in under the plans active at that time. Values the phone did not send SHALL be shown as unknown, not as zero.

#### Scenario: Point in a section
- **GIVEN** a point recorded inside section "rectangle" while its plan was active
- **WHEN** the user selects it
- **THEN** the details name the plan and section "rectangle"

#### Scenario: No speed recorded
- **WHEN** a selected point has no speed
- **THEN** speed is shown as unknown
