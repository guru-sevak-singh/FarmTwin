# Spec Delta

## Purpose

Lets the farmer record a field or farm boundary by walking it with the phone, and gets the server's accurate polygon and area for that walk, even when the phone was offline while walking.

## ADDED Requirements

### Requirement: Start a walk
"Start walk" SHALL create a new random walk ID on the phone and start recording if it was off. Every point recorded until the walk is finished SHALL carry that `walk_id`. Only one walk SHALL be active at a time. The walk screen SHALL remind the farmer to walk the centre of the bund and to finish where they started.

#### Scenario: Walk points tagged
- **WHEN** the farmer starts a walk and walks for 5 minutes
- **THEN** every point recorded in those 5 minutes carries the new walk ID
- **AND** points recorded before the start carry no walk ID

#### Scenario: No device token yet
- **WHEN** no device token is saved (see phone-setup)
- **THEN** "Start walk" is disabled, with a link to setup

#### Scenario: Second walk blocked
- **WHEN** a walk is active
- **THEN** "Start walk" is not offered until it is finished or abandoned

### Requirement: Walk progress on screen
During a walk the app SHALL show the walked path, the number of walk points, the current fix accuracy, and the distance from the current position back to the first point, so the farmer knows when the loop is closed.

#### Scenario: Back at the start
- **WHEN** the farmer returns to within a few metres of where the walk started
- **THEN** the distance to the start shows those few metres

### Requirement: Finish a walk
"Finish walk" SHALL stop tagging points, fix the walk's local point count, and stop recording if the walk started it. The walk SHALL then wait on the phone until it can be finished on the server, so finishing works offline.

#### Scenario: Finish in a field without signal
- **WHEN** the farmer finishes a 300-point walk with no network
- **THEN** the walk shows "Waiting to sync (300 points)" and nothing is lost

### Requirement: Exact point count sent to the server
The phone SHALL call `POST /api/device/walks/{walk_id}/finish` with the device token only when none of the walk's points are unsent. `point_count` SHALL be the walk's points minus those the server rejected, which it never stores. With no countable points, the walk SHALL be shown as failed.

#### Scenario: One walk point rejected
- **GIVEN** a walk has 300 points and the server rejected 1 of them
- **WHEN** the walk is finished on the server
- **THEN** the phone sends point_count 299

### Requirement: Retry until the server has every point
A 409 `walk_incomplete` SHALL keep the walk waiting: the phone keeps uploading and tries again. Network failures, timeouts and 5xx SHALL be retried like point uploads. Repeating a finish SHALL be safe, because the server returns the same result.

#### Scenario: Finish raced ahead of the points
- **WHEN** the server answers walk_incomplete with stored 200 and expected 300
- **THEN** the walk stays waiting, and is finished once the remaining points are uploaded

### Requirement: Refused walks are explained
A 422 `walk_too_small` or `walk_self_intersecting` SHALL mark the walk refused and show the server's reason; for a crossing, its location SHALL be marked on the map. Any other 4xx, such as `walk_count_mismatch`, SHALL mark the walk failed with the server's message. A refused or failed walk SHALL NOT be retried; the farmer walks again.

#### Scenario: Figure-eight walk
- **WHEN** the server answers walk_self_intersecting with a crossing location
- **THEN** the walk shows "Path crosses itself", with the crossing marked on the map
- **AND** the farmer is offered to start a new walk

### Requirement: Finished walk result
A successful finish SHALL be stored on the phone and shown: the polygon on the map, the area in every unit the server returns (m², hectares, acres, killa, and bigha when present), and the total, clean and flagged point counts. Areas SHALL come from the server, never be computed on the phone.

#### Scenario: Result shown
- **WHEN** a walk of a 1-acre field finishes successfully
- **THEN** the phone shows its shape and an area of about 0.40 hectares, 1.0 acre and 1.0 killa, as given by the server

### Requirement: Abandon a walk
The farmer SHALL be able to abandon an active or waiting walk. Its points SHALL still be kept and uploaded as normal track points, but the walk SHALL never be finished on the server and cannot be used as a boundary.

#### Scenario: Wrong field
- **WHEN** the farmer abandons a walk half-way
- **THEN** its points are still uploaded, and the walk is listed as abandoned

### Requirement: Walk list
The app SHALL list walks, newest first, with their state (active, waiting to sync, finished, refused, failed or abandoned), point count, area when finished, and what the walk was used for, if anything.

#### Scenario: Unused finished walk
- **WHEN** a finished walk has not been used for a boundary
- **THEN** the list shows it as "Finished, not used yet" with its area
