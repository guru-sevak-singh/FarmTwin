# Spec Delta

## Purpose

Connects the phone app to a FarmTwin server: the server address, the phone's device token for GPS uploads and walks, and the optional admin token for planning, checked and stored safely on the phone.

## ADDED Requirements

### Requirement: Server address
The app SHALL let the farmer set the server address, defaulting to `https://farmtwin.onrender.com`. It SHALL accept only `https://` addresses, except plain `http://` to a private network or emulator address, for local testing. A changed address SHALL apply to the next request.

#### Scenario: Default address
- **WHEN** the app is opened for the first time
- **THEN** the server address field shows `https://farmtwin.onrender.com`

#### Scenario: Insecure public address refused
- **WHEN** the farmer enters `http://example.com`
- **THEN** the app refuses it and explains that only https is allowed

### Requirement: Device token entry and check
The app SHALL ask for the device token printed by `farmtwin-admin device register`. On save, the app SHALL check it with `GET /api/device/me` (see api-access), which stores nothing. A 401 SHALL be shown as a wrong or revoked token. If the server cannot be reached, the token SHALL be saved and marked unchecked, and checked again at the next contact.

#### Scenario: Valid token
- **WHEN** the farmer saves a device token that the server accepts
- **THEN** the app shows the token as working, and recording can start

#### Scenario: Wrong token
- **WHEN** the farmer saves a device token and the server answers 401
- **THEN** the app shows "Device token not accepted" and does not mark it as working

#### Scenario: Server asleep or offline during setup
- **WHEN** the farmer saves a device token and the server does not answer
- **THEN** the token is saved and shown as "not checked yet"
- **AND** recording can start, and points are kept on the phone until a check succeeds

### Requirement: Recording does not need the server
GPS recording SHALL work once a device token has been saved, whether or not it has been checked. It SHALL NOT start before any device token is saved, so every stored point can later be sent.

#### Scenario: No token yet
- **WHEN** the farmer opens the app without a saved device token
- **THEN** the start-recording control is disabled, with a link to setup

### Requirement: Admin token is optional
The app SHALL accept an optional admin token, checked with the read-only `GET /api/units`. A 401 SHALL be shown as a wrong admin token. Recording and sync SHALL NOT depend on it. The app SHALL report whether an admin token is saved and working, for the screens that need it.

#### Scenario: No admin token
- **WHEN** only a device token is saved
- **THEN** recording and point sync work fully

#### Scenario: Admin token accepted
- **WHEN** the farmer saves an admin token and the server answers 200
- **THEN** setup shows the admin token as working

### Requirement: Each token only where it belongs
The device token SHALL be sent only to device endpoints (`/api/device/...`) and the admin token only to admin endpoints. No request SHALL carry both.

#### Scenario: Point upload
- **WHEN** the phone uploads points
- **THEN** the request carries the device token and not the admin token

### Requirement: Tokens are stored encrypted and never shown
Tokens SHALL be stored only in encrypted form, with a key kept in the phone's hardware-backed key store. After saving, the app SHALL never display a full token; it SHALL show at most its last 4 characters. Tokens SHALL NOT be written to logs or included in backups.

#### Scenario: Token masked
- **WHEN** the farmer reopens setup after saving a token
- **THEN** the token appears as dots followed by its last 4 characters

### Requirement: Rejected token stops sending, not recording
When the server answers 401 to a request, the app SHALL stop sending requests that use that token, show that the token must be replaced, and keep recording and queueing data. After a new token is saved, sending SHALL resume with everything still queued.

#### Scenario: Device token rotated while in the field
- **GIVEN** the admin rotated the phone's device token
- **WHEN** the next upload gets 401
- **THEN** recording continues, uploads stop, and the home screen asks for a new device token
- **AND** after the new token is entered, every waiting point is uploaded

### Requirement: Phone clock check
Each time the device token is checked, and after each upload, the app SHALL compare the phone's clock with the server time it was given. A difference of more than 60 seconds SHALL be shown on the home screen as a warning. Recorded points SHALL NOT be affected, because they use satellite time.

#### Scenario: Phone clock 5 minutes fast
- **WHEN** `GET /api/device/me` returns a server_time 5 minutes behind the phone's clock
- **THEN** the home screen warns that the phone's clock is 5 minutes ahead
