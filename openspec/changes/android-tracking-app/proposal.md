# Proposal

## Why

The backend (changes 1 and 2) is live, but nothing feeds it yet. Phase 1 uses an Android
phone as the "tractor", so the first job of the phone app is to record GPS points and get
every one of them to the server, however long the server sleeps or the field has no
signal. The dashboard has nothing to show until this exists.

The phone app is split into two OpenSpec changes, so each can be built, tested in the
field and archived on its own:

1. **`android-tracking-app` (this change):** setup and tokens, GPS recording, point sync,
   the Android project and CI, plus one small backend endpoint for checking a device token.
2. **`android-walks-planning` (next change):** boundary walks, the map, and planning
   (farm, plans, sections, status) on the phone. It builds on this change.

## What Changes

A new Android app in `android/` (Kotlin + Jetpack Compose, tested on a Moto G45 with
Android 15), and one new read-only backend endpoint.

- **Device check endpoint (backend).** `GET /api/device/me` with a device token answers with
  the device's ID, name and the server time, and stores nothing. The phone uses it to check
  its token and its clock. It is not specific to phones: any future FarmTwin device (such as
  the planned ESP32 trackers) can use it the same way.
- **Setup.** One screen where the farmer enters the server address (default
  `https://farmtwin.onrender.com`), the phone's **device token** and, optionally, the
  **admin token**. Each token is checked against the server and stored encrypted on the
  phone. The admin token is only stored and checked here; the planning screens that use it
  come in the next change.
- **GPS recording.** A start/stop switch runs a foreground service (with a permanent
  notification) that records the phone's own satellite fixes once per second, using
  Android's built-in location API (no Google Play services). Every fix is written to an
  on-phone database **before** anything is sent, with its own UUID and its satellite time in
  UTC. Nothing on the phone ever changes a recorded point.
- **Recording survives restarts.** With the "Allow all the time" location permission, the
  app resumes recording by itself after the phone restarts or the system stops the app,
  if the farmer had left it on.
- **Offline-first sync.** Unsent points are uploaded oldest first in batches of up to 500,
  whenever the server is reachable, and retried with back-off when it is not (Render's
  free tier sleeps and wakes slowly). The server's answer decides each point's fate:
  `accepted` and `duplicates` mean synced; `rejected` and `conflicts` are kept on the phone
  and shown, never resent automatically. The home screen shows how many points wait to be
  sent.
- **Tooling.** Gradle wrapper, unit tests, an Android build job in CI, and Android commands
  in `CLAUDE.md`.

## Capabilities

### New Capabilities
- `phone-setup`: server address, device and admin tokens, how they are checked and stored,
  and what happens when the server refuses a token.
- `phone-gps-recording`: recording satellite fixes on the phone in a foreground service,
  resuming after restarts, the stored point fields, UTC timestamps, and the rule that every
  point is saved on the phone first and never changed.
- `phone-point-sync`: uploading stored points in idempotent batches, handling each server
  outcome, retry and back-off while the server sleeps, and what the farmer sees about sync.

### Modified Capabilities
- `api-access`: adds a read-only device endpoint, `GET /api/device/me`, that confirms a device
  token and returns the device's identity and the server time.

## Impact

- **New code:** `android/` (Gradle project, one app module). The stray `android/.idea/`
  files are replaced by the new project's own ignore rules.
- **Backend:** one new route and its tests in `backend/`, a line in `backend/README.md`'s API
  table. Merging it redeploys Render. No database change.
- **Dependencies (all free and open source):** AndroidX (Compose, Room, WorkManager,
  DataStore, Lifecycle), OkHttp, kotlinx.serialization, JUnit, OkHttp MockWebServer,
  Robolectric. No Google Play services, no Google Maps.
- **CI:** `.github/workflows/ci.yml` gains an "Android: build and unit tests" job. Making it
  a required check is a GitHub ruleset change the user makes.
- **Docs:** `CLAUDE.md` gets the Android commands and status. `docs/diagrams/` gets
  `05-android-app.md` (marked **PLANNED**); `03-tracking-core.md` shows the new endpoint
  (marked planned); `01-system-overview.md` and the diagrams `README.md` show the new build
  order (phone in two changes, dashboard after them). When the change is archived these
  diagrams are checked against the code and the PLANNED marks removed.
