# api-access Specification

## Purpose

Controls who may call the FarmTwin API: phones authenticate with per-device secret tokens, and the dashboard and admin endpoints use one shared admin token, because Phase 1 has no user accounts.

## Requirements

### Requirement: Device registration via admin command
The system SHALL provide an admin command that registers a device with a name and generates a random secret token of at least 256 bits. The token SHALL be shown exactly once, when it is created. Registration SHALL NOT be possible through the public HTTP API.

#### Scenario: Register a new device
- **WHEN** the admin runs the register-device command with name "Moto G45"
- **THEN** the system creates the device with a unique device ID
- **AND** prints the device ID and its secret token once

#### Scenario: Token cannot be retrieved later
- **GIVEN** a registered device
- **WHEN** the admin lists devices
- **THEN** the output shows device IDs, names and status, but no token

### Requirement: Tokens stored only as hashes
The system SHALL store only a one-way hash of each device token and of the admin token, never the plain token. Comparisons SHALL take the same time whether or not they match.

#### Scenario: Database contains no plain tokens
- **GIVEN** a device was registered with token T
- **WHEN** the devices table is inspected
- **THEN** T does not appear in it; only its hash does

### Requirement: Device requests require a valid device token
Every device endpoint SHALL require the header `Authorization: Bearer <device-token>`. A missing, malformed, unknown or revoked token SHALL be rejected with HTTP 401 and a JSON error body, and no data from the request SHALL be stored.

#### Scenario: Wrong token rejected
- **WHEN** a client uploads points with a token that matches no device
- **THEN** the response is 401 with error code `invalid_token`
- **AND** no points are stored

#### Scenario: Missing token rejected
- **WHEN** a client calls a device endpoint without an Authorization header
- **THEN** the response is 401 with error code `missing_token`

#### Scenario: Valid token accepted
- **WHEN** a registered, active device uploads points with its own token
- **THEN** the request is processed and the points are attributed to that device

### Requirement: Device revocation and token rotation
The admin command SHALL be able to revoke a device and to issue it a new token. After either action, the old token SHALL be rejected immediately. Points already stored from the device SHALL be kept.

#### Scenario: Revoked device rejected
- **GIVEN** device D has been revoked
- **WHEN** D uploads points with its old token
- **THEN** the response is 401 with error code `invalid_token`
- **AND** D's previously stored points are still present

#### Scenario: Rotated token
- **GIVEN** the admin rotates device D's token
- **WHEN** D uses the old token
- **THEN** the response is 401
- **AND** requests with the new token succeed

### Requirement: Admin token protects dashboard and admin API
All non-device HTTP endpoints and the live-feed WebSocket (except a health check) SHALL require the shared admin token, which is configured through server environment configuration. A device token SHALL NOT be accepted where the admin token is required, and the admin token SHALL NOT be accepted on device endpoints.

#### Scenario: History query without admin token
- **WHEN** a client requests track history without the admin token
- **THEN** the response is 401

#### Scenario: Device token on admin endpoint
- **WHEN** a client calls an admin endpoint with a valid device token
- **THEN** the response is 401

#### Scenario: Health check is public
- **WHEN** any client calls `GET /health`
- **THEN** the response is 200 and reveals no farm data

### Requirement: HTTPS in production
In production the API SHALL be reachable only over HTTPS. The server SHALL refuse to start in production mode if the admin token is not configured.

#### Scenario: Missing admin token configuration
- **WHEN** the server starts in production mode without an admin token configured
- **THEN** startup fails with a clear configuration error
