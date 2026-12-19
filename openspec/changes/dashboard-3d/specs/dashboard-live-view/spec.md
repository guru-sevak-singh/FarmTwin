# Spec Delta

## Purpose

Shows where each machine is now, or was last seen, as new GPS points reach the server, without ever presenting an old or doubtful position as a current one.

## ADDED Requirements

### Requirement: Machine markers
The dashboard SHALL show one marker for each device that has a clean point, at that point's exact latitude and longitude. It SHALL be labelled with the device's current machine, or the device's name if it has no machine.

#### Scenario: First load
- **GIVEN** two devices with clean points, one attached to machine "Tractor"
- **WHEN** the dashboard loads
- **THEN** two markers are shown, one labelled "Tractor" and one with its device's name

#### Scenario: Device without points
- **WHEN** a registered device has never sent a clean point
- **THEN** it is listed as having no position, and has no marker

### Requirement: Markers move on live points
When live points arrive, each device's marker SHALL move to its newest unflagged point by recorded_at. A marker SHALL NOT move to a flagged point or to a point older than the one it shows. Movement MAY be animated between two recorded positions, but the marker SHALL NOT be shown beyond the newest one.

#### Scenario: Live batch
- **WHEN** a live message brings 10 new unflagged points for a device
- **THEN** its marker ends at the newest of them without a page reload

#### Scenario: Old backlog arrives
- **WHEN** a phone syncs points recorded yesterday
- **THEN** the marker does not move back to them

#### Scenario: Impossible jump
- **WHEN** a new point arrives flagged impossible_jump
- **THEN** the marker stays where it was

### Requirement: Age of each position
Each marker SHALL show when its position was recorded. It SHALL look live only while that time is at most 2 minutes old; after that it SHALL look inactive and say how long ago it was last seen.

#### Scenario: Phone goes offline
- **GIVEN** a live marker
- **WHEN** no newer point arrives for 2 minutes
- **THEN** the marker changes to inactive with "last seen" and its time, and stays at its last position

### Requirement: Recent trail
The live view SHALL draw each device's clean points from the last hour as a trail. New unflagged points SHALL be added in recorded_at order. The trail SHALL NOT join points more than the server's default segment gap (120 s) apart.

#### Scenario: Late points inside the hour
- **GIVEN** a trail with points at 10:00 and 10:02
- **WHEN** a point recorded at 10:01 arrives late
- **THEN** it is drawn between them

#### Scenario: Gap
- **WHEN** two neighbouring trail points are 10 minutes apart
- **THEN** no line is drawn between them

### Requirement: Flag changes applied
When the live feed reports changed flags, a trail point that became flagged SHALL be removed, and one that became clean SHALL appear. If the marker's own point became flagged, the marker SHALL return to the device's latest clean point.

#### Scenario: Spike found later
- **GIVEN** a marker is on point B
- **WHEN** B is reported as impossible_jump
- **THEN** the marker moves to the latest clean point and B leaves the trail

### Requirement: Reconnect without gaps
The dashboard SHALL show whether the live feed is connected. After losing it, the dashboard SHALL reconnect on its own with increasing waits of at most 30 seconds, and then fetch what it missed. Each point SHALL appear once, even when it arrives both ways.

#### Scenario: Connection lost for 10 minutes
- **GIVEN** a machine kept moving while the dashboard was disconnected
- **WHEN** the dashboard reconnects
- **THEN** the trail includes the missed points, each once, and the marker is at the newest clean point

#### Scenario: Silent connection
- **WHEN** nothing, not even a ping, has arrived for 75 seconds
- **THEN** the dashboard treats the connection as lost and reconnects
