# Spec Delta

## Purpose

Shows each live machine as a recognisable 3D model that moves the way the machine really moved, without suggesting anything the GPS data does not say.

## ADDED Requirements

### Requirement: Model chosen by machine type
The dashboard SHALL draw each marker as the 3D model for its current machine's type: tractor, cultivator, rotavator, plough, seed drill, sprayer, mower, trolley, harvester or axe. Letter case, spaces, hyphens and common other names SHALL NOT matter. A type without a model, and a device without a machine, SHALL be drawn as the tractor. The label SHALL keep showing the machine's or device's name.

#### Scenario: Known type
- **GIVEN** a device is assigned to a machine of type "Seed Drill"
- **WHEN** its marker is shown
- **THEN** it is drawn as a tractor with a seed drill

#### Scenario: Other name for the same machine
- **GIVEN** a machine of type "combine"
- **WHEN** its marker is shown
- **THEN** it is drawn as the combine harvester

#### Scenario: Unknown type
- **GIVEN** a machine named "Pump" of type "other"
- **WHEN** its marker is shown
- **THEN** it is drawn as the tractor and labelled "Pump"

#### Scenario: Device moved to another machine
- **WHEN** a device's current machine changes from a tractor to a mower and the dashboard has loaded that
- **THEN** its model changes to the mower at the same position

### Requirement: Drives through the recorded points
When new clean points arrive for a live marker, its model SHALL move through them in recorded_at order, on straight lines between neighbours, at the pace they were recorded. It SHALL reach the newest point within 10 seconds of its arrival, moving faster if needed, and SHALL stop there. Where neighbouring points are more than 120 s apart, the model SHALL jump instead of driving.

#### Scenario: Normal batch
- **GIVEN** a live marker and a phone that records every second
- **WHEN** 10 new points arrive together
- **THEN** the model passes through all 10 positions in order and stands on the newest within 10 seconds

#### Scenario: Corner in the batch
- **WHEN** the new points go round a field corner
- **THEN** the model goes round the corner and does not cut across it

#### Scenario: Backlog after a lost connection
- **WHEN** a phone sends 8 minutes of missed points at once
- **THEN** the model is at the newest point within 10 seconds

#### Scenario: Point flagged during the drive
- **WHEN** a point the model is still driving towards is reported as flagged
- **THEN** the model no longer goes to it and ends at the newest clean point

### Requirement: Newest position always visible
While a model is still driving, the accuracy circle SHALL already be at the newest clean point, at its exact coordinates. The label SHALL stay with the model and show the newest point's time.

#### Scenario: Model on its way
- **GIVEN** a model is driving through a new batch
- **WHEN** the user looks at the map
- **THEN** the accuracy circle is at the newest point and the model is behind it on the recorded track

### Requirement: Direction of the model
The model SHALL face the way it is driving. When standing, it SHALL face the bearing of the newest point in its last hour that had a bearing and a speed of at least 0.5 m/s, because a phone's bearing means nothing when it is still. With no such point it SHALL stay as it stopped, or, if it has not driven yet, face the newest point's own bearing, or else north.

#### Scenario: Parked tractor
- **GIVEN** a tractor drove east and then stopped, and the phone keeps sending points with random bearings at speed 0
- **WHEN** it is shown
- **THEN** it keeps facing east

#### Scenario: Phone sends no bearing
- **GIVEN** a phone that sends neither speed nor bearing
- **WHEN** its machine drives east and stops
- **THEN** the model keeps facing east

### Requirement: Moving parts follow real movement
Wheels SHALL roll by the distance the model is drawn to move, for their size, and steered wheels SHALL turn towards a curve. The trolley SHALL follow behind the tractor, and the person's legs SHALL move with the distance walked. All parts SHALL be still when the model is not driving, when its newest points show a speed below 0.5 m/s, and when the marker is inactive.

#### Scenario: Tractor stops
- **WHEN** the model reaches the newest point and no new point has arrived
- **THEN** its wheels and tools stop moving

#### Scenario: GPS wander while parked
- **GIVEN** a parked tractor whose points move by a metre or two at speed 0
- **WHEN** they arrive
- **THEN** the marker follows the newest point but its wheels and tools do not turn

#### Scenario: Inactive machine
- **WHEN** a marker has become inactive
- **THEN** its model is grey and completely still

### Requirement: Tools are only illustrations
Blades, reels, discs and spray MAY move while the model is driving. The dashboard SHALL state where its live machines are listed that the models are drawings, and that the phone cannot tell whether a tool is switched on, lowered or loaded.

#### Scenario: Reading the live list
- **WHEN** the user opens the live panel
- **THEN** the note about the drawings is shown

### Requirement: Readable at every zoom
Models SHALL keep their true size at close zoom and SHALL be enlarged when zoomed out, so that each stays recognisable. Enlarging SHALL NOT move the tractor, harvester or person off its recorded position: the middle of that body stands on it, and pulled tools and the trolley extend behind.

#### Scenario: Whole farm in view
- **WHEN** the whole farm is shown
- **THEN** each model is at least 42 pixels long on screen

### Requirement: Reduced motion
If the computer asks for reduced motion, models SHALL go straight to the newest point with no driving and no moving parts.

#### Scenario: Animations switched off
- **GIVEN** the computer is set to reduce motion
- **WHEN** new points arrive
- **THEN** the model appears at the newest point and nothing on it moves
