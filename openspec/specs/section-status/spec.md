# section-status Specification

## Purpose

Records what happens on each section over a season as an append-only, honest log that farmers can backdate and correct without ever losing what was entered.

## Requirements

### Requirement: Append status events
`POST /api/sections/{id}/events` (admin token) SHALL append an event with:
- `id` (client UUID)
- `status`: planned, land_preparation, sown, growing, harvesting, harvested or fallow
- `happened_at` (UTC with offset; may be backdated)
- `entered_at` (when the farmer entered it on the phone, UTC with offset)
- an optional `note`

The server SHALL also store its own `received_at`. A repeated id SHALL return the existing event.

#### Scenario: Backdated sowing
- **WHEN** on 10 Nov the farmer records "sown" with happened_at 3 Nov
- **THEN** the event is stored with happened_at 3 Nov and entered_at 10 Nov

#### Scenario: Event in the future
- **WHEN** happened_at is more than 1 hour after the server time
- **THEN** the response is 422 happened_at_in_future

### Requirement: Any order of statuses
Statuses SHALL be accepted in any order; no sequence is enforced.

#### Scenario: Re-sowing after a failed crop
- **WHEN** "sown" is recorded after "harvested"
- **THEN** it is accepted

### Requirement: Events are never changed or deleted
Events SHALL never be modified or deleted. A mistake SHALL be corrected by appending a retract event (`{"id", "retracts": <event id>, "entered_at", "note"?}`) that names the mistaken event. A retracted event SHALL stay in the history, marked as retracted.

#### Scenario: Wrong status corrected
- **GIVEN** "harvested" was entered by mistake
- **WHEN** a retract event for it is appended
- **THEN** the history shows "harvested" marked retracted, plus the retract event
- **AND** the current status no longer considers it

#### Scenario: Retracting twice
- **WHEN** an already retracted event is retracted again
- **THEN** the response is 409 already_retracted

### Requirement: Current status
A section's current status SHALL be the status of its latest non-retracted event by happened_at, with ties broken by entered_at and then by id. A section with no such event SHALL have no current status.

#### Scenario: Late entry of an earlier event
- **GIVEN** a section has "growing" at 1 Dec
- **WHEN** "sown" with happened_at 3 Nov is entered on 5 Dec
- **THEN** the current status stays "growing"

### Requirement: Status history
`GET /api/sections/{id}/events` SHALL return every event, including retract events, ordered by happened_at. Each SHALL show its status, happened_at, entered_at, received_at, note and retracted state, with times in UTC.

#### Scenario: Full history shown
- **GIVEN** a section with 5 events, one of them retracted
- **WHEN** its history is requested
- **THEN** all 5 events plus the retract event are returned with their dates
