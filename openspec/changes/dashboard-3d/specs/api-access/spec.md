# Spec Delta

## ADDED Requirements

### Requirement: Browser access only from configured dashboard addresses
The server SHALL let web pages read API responses only from origins listed in its environment configuration. With none configured, no other origin SHALL be allowed. An allowed origin SHALL be able to send the Authorization header with GET requests, and SHALL be able to read error responses as well as successful ones. This SHALL NOT replace the admin token: every endpoint keeps its token rules.

#### Scenario: Dashboard origin allowed
- **GIVEN** the dashboard's origin is configured
- **WHEN** a browser on that origin sends a preflight and then GET /api/farm with the admin token
- **THEN** the responses name that origin as allowed and the page can read the farm

#### Scenario: Unknown website
- **WHEN** a browser page on an origin that is not configured requests GET /api/farm
- **THEN** the response does not name that origin as allowed, so the browser hides it from the page

#### Scenario: Allowed origin without a token
- **WHEN** a page on the dashboard's origin requests GET /api/farm without a token
- **THEN** the response is 401 with error code `missing_token`
- **AND** the page can read that error

#### Scenario: Phone and tools unaffected
- **WHEN** a request arrives with no Origin header
- **THEN** it is handled exactly as before
