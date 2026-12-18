# Spec Delta

## Purpose

Lets the farmer manage the farm, its season plans, sections and section status from the phone with the admin token, queueing every edit on the phone so planning works offline and every retry is safe.

## ADDED Requirements

### Requirement: Planning screens need a working admin token
The planning screens SHALL be shown only while an admin token is saved (see phone-setup). Without one, recording and walks SHALL still work, and a finished walk SHALL wait, unused, until an admin token is added.

#### Scenario: No admin token
- **WHEN** only a device token is saved
- **THEN** the app records and walks, and the planning screens are hidden

#### Scenario: Admin token added later
- **GIVEN** a walk finished while no admin token was saved
- **WHEN** the farmer adds an admin token that the server accepts
- **THEN** the planning screens appear, and the walk can be used as a boundary

### Requirement: Planning edits available on the phone
With an admin token saved, the app SHALL let the farmer: create or rename the farm; set the farm boundary from a finished walk; create, copy, edit and archive season plans; add a section from a finished walk, edit its name, crop and purpose, re-walk it and remove it; record status events and retract them.

#### Scenario: Farm set up from the phone
- **GIVEN** the farm does not exist yet and a walk of its outline has finished
- **WHEN** the farmer names the farm and chooses that walk as its boundary
- **THEN** both edits are sent to the server, and the farm shows the walked boundary and its area

### Requirement: Every edit is queued with a client ID
Each create or append SHALL get a random UUID on the phone when the farmer saves it, and every edit SHALL be stored in an on-phone queue before it is sent. The same edit SHALL always be resent with the same ID and content, so a retry returns the stored result and never creates a second item.

#### Scenario: Section added offline
- **WHEN** the farmer adds a section with no network
- **THEN** the section is shown as "waiting to sync"
- **AND** it is created on the server once, when the network returns, even if the first attempt's response was lost

### Requirement: Queue order and dependencies
Edits SHALL be sent in the order they were made. An edit that refers to something another queued edit creates (a plan, a section, an event) or to a walk still waiting to finish SHALL be sent only after that one has succeeded.

#### Scenario: Plan, section and event made offline
- **WHEN** the farmer creates a plan, adds a section to it and records "sown" for that section, all offline
- **THEN** the server receives the plan first, then the section, then the event

#### Scenario: Section waits for its walk
- **GIVEN** a section was added from a walk that is still waiting to sync
- **WHEN** the queue runs
- **THEN** the section is sent only after the walk has finished successfully on the server

### Requirement: Outcomes of queued edits
A 200 or 201 response SHALL mark an edit done. Network failures, timeouts and 5xx SHALL be retried with growing waits, as for points. A 401 SHALL be handled as in phone-setup. Any other 4xx, including `id_conflict`, SHALL mark the edit refused and show the server's error code, message and details. A refused edit SHALL NOT be resent automatically.

#### Scenario: Overlapping section refused
- **WHEN** the server refuses a queued section with section_overlap, naming section North and an overlap of 150 m²
- **THEN** the edit is shown as refused: "Overlaps North by 150 m²"
- **AND** the farmer is offered to walk the section again or discard the edit

### Requirement: Edits depending on a refused edit are held
Edits that depend on a refused edit, or on a refused, failed or abandoned walk, SHALL be held, not sent, and shown as blocked with the reason. Edits that do not depend on it SHALL keep being sent. Discarding a refused edit SHALL also discard its held edits, after the farmer confirms.

#### Scenario: Event for a refused section
- **GIVEN** a section was refused and a "sown" event was recorded for it offline
- **WHEN** the queue runs
- **THEN** the event is held as "blocked: its section was refused"
- **AND** an unrelated status event for another section is still sent

### Requirement: Status events in the farm's time
When recording a status event, `happened_at` SHALL default to now and SHALL be allowed to be backdated, entered as a date and time in the farm's time zone and sent in UTC with an offset. `entered_at` SHALL be the phone's time when the farmer saves the event. The app SHALL NOT allow a `happened_at` in the future.

#### Scenario: Backdated sowing
- **GIVEN** the farm's time zone is Asia/Kolkata
- **WHEN** on 10 Nov the farmer records "sown" at 3 Nov 09:00 local time
- **THEN** happened_at is sent as `2026-11-03T03:30:00Z` and entered_at is the time of saving

#### Scenario: Retract a mistake
- **WHEN** the farmer retracts a "harvested" event entered by mistake
- **THEN** a retract event naming it is queued, and the history shows it as retracted after sync

### Requirement: Plan dates are calendar dates
Plan start and end dates SHALL be picked and sent as plain calendar dates (`YYYY-MM-DD`), with no time or time zone. The app SHALL require an end date on or after the start date, and an agricultural year in the form `YYYY-YY`.

#### Scenario: Plan with a start date
- **WHEN** the farmer picks 1 Nov 2026 as a plan's start date
- **THEN** start_date is sent as `2026-11-01`

### Requirement: Last server data viewable offline
The app SHALL keep the farm, plans, sections, boundaries and status histories it last read from the server, and show them offline with the time they were read. Edits not yet done SHALL be shown on top, marked as waiting, blocked or refused. Areas, shares of the farm and current statuses SHALL be the server's.

#### Scenario: Viewing plans in a field without signal
- **GIVEN** the plans were last read at 08:00
- **WHEN** the farmer opens them offline at 14:00
- **THEN** they are shown with "as of 08:00", plus any edits made since, marked waiting
