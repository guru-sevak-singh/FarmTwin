# Design

## Context

See proposal.md for why. This change builds on `android-tracking-app` and assumes it is
built and archived. From it, this change reuses:

- the `point` table, which already has a `walk_id` column (always null until now);
- `RecordingService`, which records 1 fix per second and resumes after restarts;
- `SyncEngine`, which runs ordered steps under one mutex (only the points step so far),
  with the stored back-off and the WorkManager and "every 10 s" triggers;
- the encrypted token store, the API client and the clock check (phone-setup).

Server APIs used, all live and unchanged:

- `POST /api/device/walks/{walk_id}/finish` (device token; `{"point_count": n}`; 409
  `walk_incomplete` while fewer than n are stored, 409 `walk_count_mismatch` if more, 422
  `walk_too_small` or `walk_self_intersecting` with the crossing). Spec: boundary-walk.
- Admin endpoints for the farm, farm boundaries, plans, sections, events and units. Every
  create carries a client UUID: 201 created, 200 same result again, 409 `id_conflict`.
  Specs: farm-boundary, season-planning, field-sections, section-status, area-units.

## Goals / Non-Goals

**Goals:**
- No walk or planning edit is lost or duplicated, whatever the network does.
- The farmer can walk a boundary and plan a season with no signal in the field.
- The server stays the only judge of geometry and areas.

**Non-Goals:**
- Computing areas or checking geometry on the phone.
- Downloaded offline map packs and satellite imagery (no free source); the map is a helper.
- Snapping sections to each other (the server stores boundaries as walked).
- Point lookup (`GET /api/locate`) on the phone; that is for the dashboard.

## Decisions

### D1. Walks are a tag on ordinary points
"Start walk" makes a walk ID and tells `RecordingService` to put it on every new point
until "Finish walk" or "Abandon". The service starts if it was off and remembers that the
walk started it, so finishing stops it again. Walk points are ordinary points: same table,
same upload, same 30-day clean-up once synced and the walk is no longer WAITING.

### D2. Walk state machine
Table `walk`: `id`, `started_at_ms`, `finished_at_ms`, `point_count`, `state`,
`result_json`, `error_json`, `used_for`.
`ACTIVE → WAITING → FINISHED`, with side exits `REFUSED` (422), `FAILED` (other 4xx, or no
countable points) and `ABANDONED` (farmer). A new sync step, after points, handles WAITING
walks: it sends the finish only when `count(walk points where state = UNSENT) = 0`, with
`point_count = count(walk points where state != REJECTED)`. Rejected points are never
stored by the server; conflicting ones are (as the original). `walk_incomplete`, network
errors, timeouts and 5xx keep the walk WAITING with the shared back-off. The server's result
JSON is saved as is and drawn from there (polygon, areas, counts). `used_for` records the
farm boundary or section it was used for, once that edit is done.

### D3. Planning queue with dependencies
Table `outbox`, one row per farmer action: `seq` (order made), `op_id` (the client UUID sent
as `id`, where the endpoint has one), `method`, `path`, `body_json` (fixed at save time),
`needs` (IDs it refers to: plan, section, event, walk), `creates` (the ID it makes),
`state` (WAITING / DONE / REFUSED / BLOCKED / DISCARDED), `last_error_json`.

Because the phone makes every ID itself, an edit can refer to a plan or section that exists
only in the queue; no ID swapping is ever needed. Copied plans fit too: the server gives
copied sections `uuid5(new_plan_id, str(source_section_id))` (backend-farm-planning
design D6), so the phone works out the same IDs and can queue edits on them offline.

Send rule, as a sync step after walks: take WAITING rows in `seq` order; send a row when
each ID it `needs` is either known from the server cache or `creates`d by a DONE row, and
each walk it needs is FINISHED. If a needed ID belongs to a REFUSED or BLOCKED row, or to a
REFUSED, FAILED or ABANDONED walk, the row becomes BLOCKED. Rows that can't be sent yet are
skipped, not waited on, so unrelated edits keep moving. `PUT /api/farm` and `PATCH` edits
have no ID, but they set fixed values, so resending them is harmless.

### D4. Cache for offline viewing; the server is the truth
After the queue drains, a last sync step refreshes `GET /api/farm`,
`/api/farm/boundaries`, `/api/plans?include_archived=true`, each plan opened recently, and
the histories of sections shown, storing each response with its time in table `cache`.
Screens draw the cache, then lay the queue's unfinished edits over it with their state.
Areas, shares and current status always come from the server (specs area-units,
section-status). The farm's time zone (default `Asia/Kolkata`) comes from `GET /api/farm`
and is used for status-event times and for showing times.

### D5. Map: MapLibre Native Android + OpenFreeMap tiles
MapLibre Native (BSD-2) draws OpenStreetMap vector tiles from OpenFreeMap's public style
(`https://tiles.openfreemap.org/styles/liberty`, free, no key), with "© OpenStreetMap
contributors" shown. Walk paths, polygons and crossing points are GeoJSON layers on top, so
they still draw when tiles can't load: offline, the map shows them on the plain
background, and MapLibre also caches tiles it has already shown. The style URL is one
constant, so another OSM-based source can replace it. *Alternatives:* osmdroid (raster
tiles; development has stopped) and OpenStreetMap's own tile servers (their usage policy
discourages app traffic).

### D6. Screens
Added to the navigation graph from `android-tracking-app`: Walk (live), Walks, Walk result,
and (only with an admin token) Farm, Plans, Plan, Section (edit, re-walk, status history,
record or retract an event) and Queue (waiting, blocked and refused edits, with discard).

### D7. Times entered by the farmer
`happened_at` is picked as a date and time in the farm's time zone and sent in UTC
(`java.time.ZonedDateTime` → `Instant`); `entered_at` is the phone time on save. Plan dates
are `LocalDate`, sent as `YYYY-MM-DD`. "Now" uses the phone clock; the clock warning from
phone-setup tells the farmer if it is off, since a clock more than an hour fast would make
"now" fail with `happened_at_in_future`.

### D8. Tests
- JVM unit tests with OkHttp MockWebServer: the walk count rule and state machine (including
  299 of 300), walk finish outcomes, queue order, dependencies and blocking, refused-edit
  details (`section_overlap`, `id_conflict`), copied-section IDs, time-zone conversion.
- Room DAO tests for the new tables with Robolectric.
- A manual check against the backend running on the PC, using a Neon branch that is not
  production.
- A field test: walk a measured rectangle and compare the server's area; walk with airplane
  mode on, then sync; set up a farm, a plan, two neighbouring sections and status events.

## Risks / Trade-offs

- [If the app's data is wiped, an unfinished walk's count is lost] → that walk can't be
  finished; the farmer walks again. Its points are already safe on the server.
- [Phone GPS is 3–5 m off, so neighbouring sections are often refused with
  `section_overlap` at the 0.5 m tolerance] → the refusal shows the neighbour and the area,
  and offers a re-walk; the tolerance can be raised with `farmtwin-admin` (decided in
  change 2).
- [A refused edit holds every edit that depends on it] → the Queue screen shows why and
  lets the farmer discard the chain; unrelated edits are not held.
- [OpenFreeMap is a free community service with no guarantee] → the map is optional (D5)
  and its source is one constant.
- [The admin token on the phone can change all planning data] → handled in
  `android-tracking-app` (stored encrypted, never shown, replaceable).

## Migration Plan

Room migration from the `android-tracking-app` schema: add the `walk`, `outbox` and `cache`
tables (the `point` table is unchanged). Installing the new APK over the old one keeps
every stored point. Rollback: install the previous APK only when the queue is empty and no
walk is waiting, because going back drops the new tables (uninstall and reinstall, after
Home shows 0 unsent points).

## Open Questions

None.
