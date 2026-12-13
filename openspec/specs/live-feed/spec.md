# live-feed Specification

## Purpose

Pushes newly stored GPS points and flag changes to connected dashboards in real time, so machine markers move as soon as the server receives data.

## Requirements

### Requirement: Authenticated WebSocket channel
The server SHALL offer a WebSocket at `/api/live`. Within 5 seconds of connecting, the client SHALL send `{"type": "auth", "token": "<admin token>"}`. A wrong token or a timeout SHALL close the connection with code 4401. Tokens SHALL NOT be accepted in the URL.

#### Scenario: Valid authentication
- **WHEN** a dashboard connects and sends the correct admin token
- **THEN** the server replies `{"type": "ready"}` and starts sending events

#### Scenario: No authentication
- **WHEN** a client connects and sends nothing for 5 seconds
- **THEN** the connection is closed with code 4401

### Requirement: New point events
After an upload is committed, the server SHALL send every connected client one `{"type": "points", "points": [...]}` message with each newly accepted point, sorted by recorded_at. Points SHALL use the same fields as history. Duplicates, conflicts and rejected points SHALL NOT be sent.

#### Scenario: Live upload
- **GIVEN** a dashboard is connected
- **WHEN** a device uploads 3 new points
- **THEN** the dashboard receives one points message with those 3 points within 2 seconds of the upload response

#### Scenario: Retried batch
- **WHEN** a device re-sends a batch that was already stored
- **THEN** no points message is sent

### Requirement: Flag change events
When recomputation changes the flags of points already stored, the server SHALL send `{"type": "flags_changed", "points": [{"id", "flags"}]}` to every connected client.

#### Scenario: Spike resolved by next point
- **GIVEN** the dashboard received point B, which was unflagged
- **WHEN** the next upload makes B part of a spike
- **THEN** the dashboard receives flags_changed for B with `impossible_jump`

### Requirement: Late points marked
Points whose recorded_at is more than the backfill threshold (default 120 s) before the server time SHALL carry `"backfill": true` in point events. Clients SHALL NOT move a live marker to a point older than the one it already shows.

#### Scenario: Offline backlog arrives
- **WHEN** a phone syncs points recorded yesterday
- **THEN** they arrive with backfill true and do not pull the live marker back in time

### Requirement: No replay guarantee
The live feed SHALL be best-effort: missed messages are not replayed. Clients SHALL catch up after reconnecting by using the history and latest-position endpoints. The server SHALL send a ping at least every 30 seconds.

#### Scenario: Dashboard reconnects
- **GIVEN** a dashboard was disconnected for 10 minutes
- **WHEN** it reconnects
- **THEN** it receives only new events, and can fetch the gap via GET /api/history/points
