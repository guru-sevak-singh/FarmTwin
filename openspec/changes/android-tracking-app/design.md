# Design

## Context

See proposal.md for why. What this change must fit:

- **Device endpoints** (device token): `POST /api/device/points` (1–500 points; every point
  comes back under exactly one of `accepted`, `duplicates`, `conflicts`, `rejected`). Spec:
  gps-ingestion. Device tokens are checked by `require_device` in
  `backend/src/farmtwin/api/deps.py`, which this change reuses for the new endpoint.
- **Admin token**: only checked here (`GET /api/units`); the next change,
  `android-walks-planning`, uses it for planning.
- **Errors** are JSON: `{"error": "<code>", "message": "<text>", ...details}`.
- **Server**: Render free tier, asleep after ~15 minutes idle, 30–60 s to wake.
- **Phone**: Moto G45, Android 15 (API 35). Motorola is known for stopping background apps
  to save battery. It is the user's own phone, so broad location permission is acceptable.
- `android/` holds only an Android Studio `.idea/` folder; there is no project yet.

## Goals / Non-Goals

**Goals:**
- No GPS point is ever lost or duplicated, whatever the network does and however long the
  server sleeps.
- Points are the phone's real satellite fixes with satellite time, untouched.
- Recording keeps going through screen-off, app kills and phone restarts until the farmer
  stops it.
- The sync engine is built so the next change can add walk finishes and the planning queue
  as further steps, without reworking point sync.
- Small enough for one person to read: one module, no dependency-injection framework.

**Non-Goals:**
- Boundary walks, the map and planning screens (change `android-walks-planning`).
- Play Store release, release signing, iOS, other phones (only the Moto G45 is tested).
- Track history or the live view on the phone (that is the dashboard).
- Machine assignment, device registration or settings (they stay in `farmtwin-admin`).
- Translations: all text goes in string resources so Hindi or Punjabi can be added later.

## Decisions

### D1. One Gradle module, Kotlin + Compose, minSdk 29, targetSdk 35
`android/` becomes a standard Android Studio project with a single `app` module, Gradle
wrapper (Kotlin DSL) and a version catalog (`gradle/libs.versions.toml`). Package
`farm.farmtwin.app`. minSdk 29 (Android 10) keeps old-API workarounds out; targetSdk and
compileSdk 35 match the test phone. JDK: the one bundled with Android Studio. Builds run
on Windows with `.\gradlew.bat`. *Alternative:* several modules (core, data, ui): more
structure than one app needs.

### D2. Android's own `LocationManager` with the GPS provider, not Google's fused provider
`LocationManagerCompat.requestLocationUpdates(GPS_PROVIDER, interval 1000 ms, min distance 0)`.
The fused provider is part of proprietary Google Play services (project rule 3), mixes in
Wi-Fi and cell positions, and may smooth fixes: all bad for accuracy-first. The GPS
provider gives raw satellite fixes whose `getTime()` is UTC from the satellites, which
becomes `recorded_at` (formatted `yyyy-MM-dd'T'HH:mm:ss.SSS'Z'`; `ISO_INSTANT` is not used
because it drops `.000`). `hasAccuracy()`, `hasSpeed()`, `hasBearing()`, `hasAltitude()`
and `hasVerticalAccuracy()` decide which optional fields exist; bearing is normalised to
`[0, 360)`. `battery_pct` comes from `BatteryManager.BATTERY_PROPERTY_CAPACITY`. The fix's
`elapsedRealtimeNanos` is kept on the phone (not sent) to diagnose time problems. Recording
runs at 1 Hz all the time, parked or moving (decided at review).

### D3. Foreground service of type `location`, with background location so it can resume
`RecordingService` (`foregroundServiceType="location"`) holds the location listener and a
partial wake lock, and returns `START_STICKY`.

Permissions: `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION`,
`ACCESS_BACKGROUND_LOCATION`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_LOCATION`,
`POST_NOTIFICATIONS`, `INTERNET`, `ACCESS_NETWORK_STATE`, `WAKE_LOCK`,
`RECEIVE_BOOT_COMPLETED`, `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`.

Android only lets a location service start, or be restarted, from the background when the
app holds background location ("Allow all the time"); since Android 11 that is a separate
step in the phone's settings after the in-app request. The permission flow does it in two
steps: precise location first, then a screen explaining why "Allow all the time" is needed,
with a button to the setting.

A "should be recording" flag is saved when the farmer starts or stops. It is acted on in
three places:
- `BOOT_COMPLETED` receiver: after a restart and the first unlock (the database and
  Keystore are not readable before it), start the service if the flag is set. Location
  services may be started from `BOOT_COMPLETED` on Android 15; only other types
  (dataSync, camera, media, microphone and phone call) are restricted.
- `START_STICKY`: Android restarts the service after killing it.
- A WorkManager check every 15 minutes restarts it if the flag is set but it is not
  running (Motorola sometimes stops services without a restart).

Without "Allow all the time", recording works only when started from the app, and none of
these three can restart it; the home screen warns that recording won't resume by itself
(spec phone-gps-recording). The app
also asks once to be exempted from battery optimisation, which Motorola needs.
*Alternative considered:* no background permission and a "tap to resume" notification.
Rejected at review: it's the user's own phone, and an unnoticed stop loses a day of track.

### D4. Room (SQLite) is the on-phone store
Table `point`: `id` (UUID text, primary key); raw columns (`recorded_at_ms`, `lat`, `lon`,
`altitude_m`, `accuracy_m`, `vertical_accuracy_m`, `speed_mps`, `bearing_deg`,
`battery_pct`, `provider`, `walk_id`, `elapsed_realtime_ns`); sync columns (`state`:
UNSENT / SYNCED / REJECTED / CONFLICT, `reason`, `synced_at_ms`). Indexes on
`(state, recorded_at_ms)` and `walk_id`. `walk_id` is always null in this change; it is
there so the next change needs no table migration.

Each fix is inserted in its own transaction (1 per second is trivial for SQLite; WAL mode
is Room's default). The DAO has no statement that updates raw columns, only the sync
columns, which enforces "recorded points never change". Serialisation is deterministic
(fixed field order, Kotlin's shortest round-trip `Double` text, absent fields left out), so
a resend is byte-identical. *Alternative:* store the JSON text of each point. That doubles
the storage for no gain, given deterministic serialisation, which a unit test pins.

### D5. One sync engine with ordered steps, two triggers
`SyncEngine` runs a list of steps under a `Mutex`, so only one run happens at a time. This
change has one step: point batches. The next change appends walk finishes and the planning
queue, which must run after points.

Triggers: the recording service calls it every 10 s while recording; a unique WorkManager
job (`NetworkType.CONNECTED`, enqueued again after each run that left work) covers the
rest, including after a reboot; "Sync now" runs it at once. Back-off: 5 s doubling to
5 min, stored so it survives restarts, reset by any successful response. HTTP: OkHttp,
connect timeout 30 s, read timeout 100 s, call timeout 120 s (Render's cold start is
30–60 s). JSON: kotlinx.serialization. *Alternatives:* Retrofit (an extra layer over OkHttp
for a handful of endpoints) and Ktor client (larger): not needed.

Batch outcome rules are exactly the phone-point-sync spec; a point in none of the four
lists stays UNSENT. A whole-batch 4xx other than 401 pauses point uploads (a stored flag)
until "Sync now" or the next app start.

### D6. `GET /api/device/me` for checking a device token (backend)
A new route in `backend/src/farmtwin/api/routes/`, next to the device routes, with
`DeviceDep` (so missing, unknown, revoked and admin tokens get 401 exactly like the other
device endpoints) and no database write. It returns `device_id`, `name` and `server_time`
(UTC with `Z`, the same format as the upload response). Nothing in it is phone-specific, so
the ESP32 trackers planned for later can use it the same way. Tests are added to
`backend/tests/test_api_access.py`. The admin token is checked with the existing
`GET /api/units`. *Alternative:* finishing a made-up walk and treating `walk_incomplete` as
"token OK". It needs no backend change but relies on a side effect. Rejected at review.

### D7. Tokens encrypted with an Android Keystore key
An AES-256-GCM key is made in the Android Keystore (hardware-backed on the Moto G45, never
exportable); tokens are encrypted with it and the ciphertext kept in DataStore.
`android:allowBackup="false"` and data-extraction rules keep tokens and the database out
of cloud backups and device transfers. OkHttp logging is off in release builds and hides
`Authorization` in debug builds. *Alternative:* `androidx.security:security-crypto`
(EncryptedSharedPreferences), which Google deprecated in 2025.

### D8. Clock check from server time
`recorded_at` uses satellite time (D2), so the phone clock affects no point. It will
affect `entered_at` and "now" for status events in the next change. The app compares the
phone clock with `server_time` from `GET /api/device/me` and from each upload response;
more than 60 s apart shows a warning on Home (spec phone-setup).

### D9. UI structure
One `Activity`, Compose + Material 3, Navigation Compose, a `ViewModel` per screen, and
manual wiring through an `AppContainer` (no Hilt). Screens in this change: Home (record
switch, GPS status, sync status, warnings), Setup, Permissions and Sync details. The next
change adds its screens to the same navigation graph.

### D10. Tests
- Backend: pytest tests for `GET /api/device/me` (valid, missing, unknown, revoked and admin
  token; nothing written), run in CI like the other backend tests.
- JVM unit tests: point serialisation (field omission, bearing, time format), batch-outcome
  handling, back-off, token checks, with OkHttp MockWebServer replaying the server's
  documented responses (including 401, 422, timeouts and slow answers).
- Room DAO tests run on the JVM with Robolectric, so CI needs no emulator.
- A manual check against the real backend running on the PC before the field test.
- A field test on the Moto G45: record an hour with the screen off; restart the phone while
  recording; turn on airplane mode for a while, then sync.

### D11. CI job
`.github/workflows/ci.yml` gets **Android: build and unit tests** on `ubuntu-latest`:
Temurin JDK 17, `gradle/actions/setup-gradle`, then
`./gradlew lintDebug testDebugUnitTest assembleDebug` in `android/`. Making it a required
check is a ruleset setting the user changes on GitHub.

## Risks / Trade-offs

- [Motorola stops the service to save battery] → battery-optimisation exemption, wake lock,
  `START_STICKY`, the 15-minute WorkManager check, and a field test of an hour screen-off.
- [After a restart, recording resumes only after the first unlock] → the database and the
  token key can't be read before it; the gap is usually a few seconds, and a field test
  measures it.
- [Background location ("Allow all the time") lets the app read location at any time] →
  the app reads location only while the recording service runs, shown by its permanent
  notification; it's the user's own phone (decided at review).
- [1 Hz at all times means many points (~29,000 per 8-hour day, ~3–4 MB on the phone,
  ~6 MB of mobile data)] → accepted at review; synced points are deleted after 30 days; the
  interval is one constant if it must change.
- [Uploading every 10 s keeps the Render service awake while tracking] → the free tier's 750
  hours a month cover one service running all month.
- [A backend change rides along with the phone app] → it is one read-only route; it merges
  and deploys with this change's PR and is tested in CI like the rest of the backend.
- [The admin token on the phone can change all planning data] → it is optional, stored
  encrypted and never shown; if the phone is lost, make a new admin token (README).

## Migration Plan

Backend: the new route deploys when the PR merges (Render redeploys `backend/` changes);
no database migration. Phone: build the debug APK and install it over USB from Android
Studio or with `adb install`. Rollback: uninstall the app once Home shows 0 unsent points;
the backend route is harmless and can stay.

## Open Questions

- App name and icon on the home screen (cosmetic; "FarmTwin" until decided).
