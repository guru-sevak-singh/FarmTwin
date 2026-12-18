# Spec Delta

## Purpose

Sends the points stored on the phone to the server in idempotent batches, whenever the server can be reached, so that long offline periods and a sleeping server never lose or duplicate a point.

## ADDED Requirements

### Requirement: Batched upload, oldest first
The app SHALL upload unsent points to `POST /api/device/points` with the device token, in batches of at most 500, oldest `recorded_at` first. A batch SHALL be retried with exactly the same points and content until the server gives a per-point answer for it.

#### Scenario: Backlog after two days offline
- **GIVEN** 30,000 points are waiting
- **WHEN** the server becomes reachable
- **THEN** they are sent in batches of at most 500, oldest first, until none are waiting

### Requirement: When uploads happen
While recording and online, the app SHALL upload at least every 10 seconds, so the dashboard's live view stays current. When not recording, it SHALL upload waiting points whenever the phone has a network connection, also after a restart. The farmer SHALL be able to start an upload at once with "Sync now".

#### Scenario: Points waiting after recording stopped
- **GIVEN** recording stopped while 2,000 points were unsent and there was no network
- **WHEN** the phone gets a network connection later, with the app closed
- **THEN** the 2,000 points are uploaded without the farmer opening the app

### Requirement: Per-point outcome handling
For a 200 response, points listed under `accepted` or `duplicates` SHALL be marked synced. Points under `rejected` SHALL be marked rejected with the server's reason, and points under `conflicts` marked conflicting; neither SHALL be sent again automatically. A point in none of the lists SHALL stay unsent.

#### Scenario: Response lost, batch resent
- **GIVEN** a batch of 100 points was stored by the server but the response never arrived
- **WHEN** the phone sends the same batch again
- **THEN** the server lists all 100 under duplicates and the phone marks them synced

#### Scenario: One bad point in a batch
- **WHEN** the server rejects 1 point of a batch of 500 with `lat_out_of_range`
- **THEN** the other 499 are marked synced
- **AND** the rejected point is kept on the phone, marked rejected with that reason, and not resent

### Requirement: Sleeping or unreachable server
Network failures, timeouts and 5xx responses SHALL leave the batch unsent and be retried with growing waits, from 5 seconds up to at most 5 minutes. The app SHALL wait at least 90 seconds for a response, so a free-tier server waking from sleep is not treated as down.

#### Scenario: Server cold start
- **GIVEN** the server has been asleep for an hour
- **WHEN** the phone sends a batch and the server takes 50 seconds to answer
- **THEN** the batch succeeds on that first attempt

#### Scenario: No network for an afternoon
- **WHEN** every upload fails for 4 hours
- **THEN** the phone keeps recording, retries at most every 5 minutes, and loses no point

### Requirement: Request errors stop the queue visibly
A 401 SHALL be handled as described in phone-setup. Any other 4xx answer to a whole batch SHALL pause point uploads, keep the points unsent, and show the server's error code and message. Uploads SHALL resume on "Sync now" or the next app start.

#### Scenario: Unexpected 422 for a batch
- **WHEN** the server answers a batch with 422
- **THEN** no point of it is marked synced, uploads pause, and the home screen shows the error

### Requirement: Sync status shown to the farmer
The home screen SHALL show the number of unsent points, the time of the last successful upload, and the server state: reachable, waking or unreachable, or token not accepted. Rejected and conflicting points SHALL be counted, and listable with their reasons.

#### Scenario: Everything sent
- **WHEN** all points are synced
- **THEN** the home screen shows 0 unsent and the time of the last upload

#### Scenario: Rejected points visible
- **GIVEN** 2 points were rejected
- **WHEN** the farmer opens the sync details
- **THEN** both are listed with their recorded time and rejection reason
