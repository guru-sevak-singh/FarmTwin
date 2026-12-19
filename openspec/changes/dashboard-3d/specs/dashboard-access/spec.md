# Spec Delta

## Purpose

Lets the farm's owner open the web dashboard safely with the shared admin token, and tells them honestly when the server is waking up or cannot be reached.

## ADDED Requirements

### Requirement: Sign in with the admin token
The dashboard SHALL show no farm data until the user enters the admin token and the server accepts it. A token the server refuses SHALL NOT be kept. The published website files SHALL NOT contain any token.

#### Scenario: Correct token
- **WHEN** the user enters the correct admin token
- **THEN** the dashboard opens and loads the farm

#### Scenario: Wrong token
- **WHEN** the server answers 401 to the entered token
- **THEN** the dashboard says the token was not accepted and stays on the sign-in page

#### Scenario: Server asleep during sign-in
- **WHEN** the token is entered while the server cannot be reached
- **THEN** the dashboard shows that it is waiting for the server, not that the token is wrong

### Requirement: Token storage
By default the token SHALL be kept only for the current browser tab session. It SHALL be kept after the browser closes only if the user chooses "Remember on this computer". The token SHALL be sent only to the FarmTwin backend, and SHALL NOT appear in any web address, log message or on screen after sign-in.

#### Scenario: Not remembered
- **GIVEN** the user signed in without choosing to be remembered
- **WHEN** they close the tab and open the dashboard in a new one
- **THEN** the sign-in page is shown

#### Scenario: Remembered
- **GIVEN** the user chose "Remember on this computer"
- **WHEN** they reopen the browser and the dashboard
- **THEN** it opens without asking for the token

### Requirement: Sign out and rejected tokens
Signing out SHALL delete the stored token, close the live connection and clear the farm data from the page. If the server later answers 401 to the stored token, the dashboard SHALL do the same and ask for a token again.

#### Scenario: Token replaced on the server
- **GIVEN** a signed-in dashboard
- **WHEN** the admin token is replaced on the server and the next request gets 401
- **THEN** the old token is deleted and the sign-in page explains that a new token is needed

### Requirement: Waking server
The page itself SHALL open even when the backend is asleep. While the backend does not answer, the dashboard SHALL say that the server is waking up, how long it has waited, and that this can take about a minute, and SHALL keep trying. After 3 minutes it SHALL say that the server cannot be reached, and SHALL still keep trying.

#### Scenario: Cold start
- **GIVEN** the backend is asleep
- **WHEN** the dashboard is opened
- **THEN** a waking message is shown within 5 seconds
- **AND** the farm appears without a reload once the backend answers

#### Scenario: Server stays down
- **WHEN** the backend has not answered for 3 minutes
- **THEN** the dashboard says it cannot reach the server and continues to retry

### Requirement: View only
The dashboard SHALL NOT offer any action that changes data on the server, and SHALL send only read requests and the live feed's sign-in message.

#### Scenario: Using every screen
- **WHEN** a user opens every view and panel
- **THEN** every HTTP data request the dashboard sent used the GET method

### Requirement: Let the server sleep
When its tab has been hidden for 5 minutes, the dashboard SHALL close its live connection and send no requests until the tab is visible again, so a forgotten tab does not keep the free server awake.

#### Scenario: Forgotten tab
- **WHEN** the tab has been hidden for 5 minutes
- **THEN** no further requests are sent
- **AND** when the tab is shown again, it reconnects and catches up
