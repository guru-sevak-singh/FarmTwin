# Spec Delta

## ADDED Requirements

### Requirement: Device token self-check
`GET /api/device/me` SHALL accept a device token and return 200 with `{"device_id", "name", "server_time"}` (server_time in UTC). It SHALL store and change nothing. Like every device endpoint it SHALL reject a missing, unknown or revoked token, and the admin token, with 401. It SHALL work the same for any kind of device, not only phones.

#### Scenario: Valid device token
- **GIVEN** device "Moto G45" is registered and active
- **WHEN** it calls `GET /api/device/me` with its token
- **THEN** the response is 200 with its device ID, the name "Moto G45" and the server's current UTC time

#### Scenario: Revoked device
- **GIVEN** device D has been revoked
- **WHEN** D calls `GET /api/device/me` with its old token
- **THEN** the response is 401 with error code `invalid_token`

#### Scenario: Admin token refused
- **WHEN** a client calls `GET /api/device/me` with the admin token
- **THEN** the response is 401

#### Scenario: Nothing stored
- **WHEN** a device calls `GET /api/device/me` 100 times
- **THEN** no point, walk or device record is created or changed
