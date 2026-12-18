# Spec Delta

## Purpose

Records the phone's own satellite (GNSS) position fixes as accurate, timestamped GPS points while the phone acts as the tractor, and saves every point on the phone before anything is sent.

## ADDED Requirements

### Requirement: Start and stop recording
The app SHALL have one control to start and stop recording. While recording, it SHALL run as a foreground service with a notification that cannot be dismissed and shows that FarmTwin is recording. Recording SHALL continue with the screen off, with the app in the background and after the app is swiped away, until the farmer stops it.

#### Scenario: Screen off in the tractor
- **GIVEN** recording is on
- **WHEN** the screen is turned off for an hour
- **THEN** points keep being recorded for that hour, about one per second

#### Scenario: Stop
- **WHEN** the farmer stops recording
- **THEN** no further points are recorded and the notification disappears

### Requirement: Satellite fixes only, once per second
The app SHALL record fixes from the phone's GNSS receiver only, never network or Wi-Fi positions, requesting one fix per second with no minimum distance. It SHALL record every fix it receives and SHALL NOT drop, average or smooth fixes; judging quality is the server's job.

#### Scenario: Low-accuracy fix kept
- **WHEN** the receiver delivers a fix with 35 m accuracy
- **THEN** it is stored and later uploaded like any other fix

#### Scenario: Parked tractor
- **WHEN** the phone does not move for 10 minutes while recording
- **THEN** about 600 points are still recorded

### Requirement: Point identity and time
Each fix SHALL be stored as a new point with a random UUID made on the phone. `recorded_at` SHALL be the fix's own satellite time, in UTC with millisecond precision and a `Z` suffix, never the phone's wall clock.

#### Scenario: Phone clock wrong
- **GIVEN** the phone's clock is set 2 hours ahead
- **WHEN** a fix is recorded
- **THEN** its recorded_at is the satellite time of the fix, not the phone's clock time

#### Scenario: Timestamp format
- **WHEN** a fix's time is 10:00:00.250 UTC on 1 Dec 2026
- **THEN** recorded_at is `2026-12-01T10:00:00.250Z`

### Requirement: Point fields
Each point SHALL store `lat` and `lon` (WGS84 degrees, full double precision) and `provider` `gps`. It SHALL store `altitude_m`, `accuracy_m`, `vertical_accuracy_m`, `speed_mps` and `bearing_deg` only when the fix reports them, and `battery_pct` from the battery level at that moment. A missing value SHALL be left out, never sent as 0.

#### Scenario: Fix without bearing
- **WHEN** a fix has no bearing (the phone is standing still)
- **THEN** the point has no bearing_deg, rather than bearing 0

#### Scenario: Bearing range
- **WHEN** a fix reports bearing 360.0
- **THEN** the point's bearing_deg is 0.0, within the server's 0..<360 range

### Requirement: Saved on the phone first
Every point SHALL be written to the phone's database, and the write committed, before it is offered for upload. A point SHALL survive the app being killed, the phone restarting and the battery running out after it was committed.

#### Scenario: App killed while recording
- **GIVEN** 1,000 points were recorded and 600 uploaded
- **WHEN** the system kills the app and the farmer reopens it
- **THEN** the other 400 points are still on the phone and get uploaded

### Requirement: Recorded points never change
The phone SHALL NOT change a stored point's id, time, position or other recorded values. Only its sync state may change.

#### Scenario: Retry sends identical content
- **WHEN** a point is uploaded a second time after a lost response
- **THEN** its content is byte-for-byte the same as the first time, so the server reports it as a duplicate

### Requirement: Resume after a restart
If recording was on when the phone restarted or the system stopped the app, recording SHALL resume by itself, without the farmer opening the app, once the phone is unlocked after the restart. It SHALL NOT resume if the farmer had stopped it.

#### Scenario: Phone restarts in the tractor
- **GIVEN** recording is on
- **WHEN** the phone restarts and is unlocked
- **THEN** recording resumes and the notification is back, without the app being opened

#### Scenario: Stopped before the restart
- **GIVEN** the farmer stopped recording
- **WHEN** the phone restarts
- **THEN** recording stays off

### Requirement: Permissions and receiver state are explained
Before recording, the app SHALL ask for precise location, location "Allow all the time" and notification permission, and explain why. Without precise location, or with location turned off, recording SHALL NOT start and the app SHALL say what to change.

#### Scenario: Only approximate location granted
- **WHEN** the farmer grants approximate but not precise location
- **THEN** recording does not start, and the app explains that precise location is needed

### Requirement: Recording without "Allow all the time"
If the farmer grants precise location only while the app is in use, recording SHALL still work when started from the app, but the home screen SHALL warn that recording cannot resume by itself after a restart, with a shortcut to the setting.

#### Scenario: Background location refused
- **WHEN** the farmer grants precise location "only while using the app"
- **THEN** recording can be started, and the home screen shows the "won't resume after a restart" warning

### Requirement: Live recording status
While recording, the home screen SHALL show the time since the last fix, its accuracy in metres, and the number of points recorded today. Before the first fix it SHALL show "Waiting for GPS".

#### Scenario: No fix indoors
- **WHEN** recording starts indoors and no fix arrives
- **THEN** the home screen shows "Waiting for GPS" and no points are stored

### Requirement: Local retention
Points not yet confirmed by the server SHALL never be deleted from the phone. Confirmed points SHALL be kept for at least 30 days after they were recorded, and MAY then be deleted to save space.

#### Scenario: Long offline period
- **GIVEN** the phone has been offline for 45 days
- **WHEN** the clean-up runs
- **THEN** no unsent point is deleted
