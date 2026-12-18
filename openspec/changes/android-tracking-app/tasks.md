# Tasks

## 1. Backend: device self-check (spec api-access)

- [ ] 1.1 Add `GET /api/device/me` (design D6) using the existing device-token dependency, returning `device_id`, `name` and `server_time`, and verify with new tests in `backend/tests/test_api_access.py` for a valid, missing, unknown, revoked and admin token, and that no row is written (`uv run pytest tests/test_api_access.py`)
- [ ] 1.2 Add the endpoint to the API table in `backend/README.md` and verify `uv run ruff check .` and `uv run ruff format --check .` pass

## 2. Android project and build

- [ ] 2.1 Create the Android Studio project in `android/` (single `app` module, Kotlin DSL, Gradle wrapper, `gradle/libs.versions.toml`, package `farm.farmtwin.app`, minSdk 29, target and compileSdk 35, Compose + Material 3), replace the stray `.idea/` files with a proper `android/.gitignore`, and verify `.\gradlew.bat assembleDebug` builds and the empty app opens on the Moto G45
- [ ] 2.2 Add the dependencies from design D4, D5, D7 and D10 (Room, WorkManager, DataStore, OkHttp, kotlinx.serialization, JUnit, MockWebServer, Robolectric) and verify `.\gradlew.bat testDebugUnitTest` runs a placeholder test
- [ ] 2.3 Add the "Android: build and unit tests" job to `.github/workflows/ci.yml` (design D11) and verify it passes on the PR
- [ ] 2.4 Add the Android commands (build, test, install with adb, where the APK is written) and status to `CLAUDE.md`, and an `android/README.md` with Windows and PowerShell setup steps, and verify each command runs as written

## 3. Setup and tokens (spec phone-setup)

- [ ] 3.1 Implement the encrypted token store (Keystore AES-GCM + DataStore, backups off) and verify with a Robolectric test that only ciphertext is stored and that tokens are shown masked to the last 4 characters
- [ ] 3.2 Implement the API client (OkHttp, timeouts from design D5, error JSON parsing, `Authorization` hidden in logs, each token only on its own endpoints) and verify with MockWebServer which token each call carries
- [ ] 3.3 Implement the token checks (device: `GET /api/device/me`; admin: `GET /api/units`), including the "not checked yet" state and the clock check (design D8), and verify each outcome (OK, 401, no answer, clock 5 minutes fast) with MockWebServer
- [ ] 3.4 Build the Setup screen (server address with the https rule, device token, optional admin token) and the 401 handling that stops sending but not recording, and verify the spec scenarios by unit test and on the phone

## 4. GPS recording (spec phone-gps-recording)

- [ ] 4.1 Create the Room database and the `point` table and DAO with no update of raw columns (design D4), and verify with Robolectric tests that points survive reopening the database and that only sync columns can change
- [ ] 4.2 Implement the fix-to-point mapping (UUID, satellite time as `...SSSZ`, optional fields only when present, bearing in [0, 360), battery) and deterministic serialisation, and verify with unit tests, including the timestamp, bearing 360 and missing-bearing scenarios
- [ ] 4.3 Implement the `location` foreground service with the GPS provider at 1 s, wake lock, notification and `START_STICKY` (design D3), and verify on the phone that an hour with the screen off records about 3,600 points
- [ ] 4.4 Implement the permission flow in two steps (precise location and notifications, then "Allow all the time", then battery optimisation) with the warnings for missing permissions, and verify on the phone with approximate-only location, "only while using the app", and location switched off
- [ ] 4.5 Implement resuming (the "should be recording" flag, the `BOOT_COMPLETED` receiver, the 15-minute WorkManager check) and verify on the phone that recording resumes after a restart and after force-stopping the service, and stays off when the farmer had stopped it
- [ ] 4.6 Build the Home recording status ("Waiting for GPS", time since the last fix, accuracy, points today) and verify on the phone indoors and outdoors
- [ ] 4.7 Implement the 30-day clean-up of synced points as a daily WorkManager job, and verify with a Robolectric test that unsent points are never deleted

## 5. Point sync (spec phone-point-sync)

- [ ] 5.1 Implement point batch upload (at most 500, oldest first, identical resend) with the per-point outcome rules, and verify with MockWebServer tests for accepted, duplicates, rejected, conflicts and a point missing from every list
- [ ] 5.2 Implement the sync engine with ordered steps (design D5), its triggers (every 10 s while recording, WorkManager on network, "Sync now"), the single-run mutex and the stored back-off from 5 s to 5 min, and verify with tests that a timeout or 5xx retries the same batch and that a 50 s response still succeeds
- [ ] 5.3 Implement the pause on a whole-batch 4xx and the sync status on Home and in Sync details (unsent count, last upload, server state, rejected and conflicting list), and verify by unit test and on the phone
- [ ] 5.4 Verify the 30,000-point backlog scenario with a MockWebServer test that drops some responses: every point ends synced exactly once and batches go oldest first

## 6. Integration checks

- [ ] 6.1 Run the phone against the backend on the PC (`uv run uvicorn farmtwin.api.main:app --host 0.0.0.0`, phone on the same Wi-Fi, `DATABASE_URL` pointed at a Neon branch that is not production, a test device token and admin token) and verify the token checks pass and recorded points appear through `GET /api/history/points`
- [ ] 6.2 Field test on the Moto G45 against production: an hour in the tractor with the screen off, a phone restart while recording, an hour in airplane mode followed by sync; verify no gaps or duplicates in `GET /api/history/points` and write the results into `android/README.md`

## 7. Diagrams

- [ ] 7.1 Update `docs/diagrams/05-android-app.md`, the `GET /api/device/me` parts of `03-tracking-core.md`, `01-system-overview.md` and `docs/diagrams/README.md` to match what was built, remove the PLANNED marks for this change, and verify the Mermaid renders on GitHub in the PR

## Workflow follow-up

- Make "Android: build and unit tests" a required check in the GitHub ruleset (the user does this on GitHub).
- Archive the change with `/openspec-archive-change` once the PR is merged and the diagrams match.
- Then build the next change, `android-walks-planning`.
