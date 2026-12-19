# Spec Delta

## Purpose

Shows the farm's land on a 3D map: its walked boundary, each season plan's sections, and what is growing where and at what stage, exactly as the server holds it.

## ADDED Requirements

### Requirement: 3D map of the farm
The dashboard SHALL show a map that can be moved, zoomed, turned and tilted, with a control that returns to the whole farm. The map background SHALL come from OpenStreetMap data, with its attribution visible. Boundaries, tracks and markers SHALL still be shown when the background cannot load.

#### Scenario: Background unavailable
- **WHEN** the map background cannot be loaded
- **THEN** the boundary, sections, tracks and markers are shown on a plain background

#### Scenario: Back to the farm
- **WHEN** the user has moved far away and uses the "whole farm" control
- **THEN** the whole farm boundary is in view

### Requirement: Positions drawn accurately
Boundaries, track points and markers SHALL be drawn from the server's WGS84 coordinates without rounding, smoothing or simplifying them. At close zoom, a drawn position SHALL be within 0.05 m of its true place on the map, anywhere on the farm. Height SHALL NOT be taken from GPS altitude; everything is drawn on flat ground.

#### Scenario: Point on a boundary corner
- **GIVEN** a track point with the same coordinates as a boundary corner
- **WHEN** both are shown at close zoom
- **THEN** they are drawn at the same place, within 0.05 m

### Requirement: Farm boundary
The dashboard SHALL draw the farm's current boundary and show the farm's name, boundary version and area in every unit the server gives. If there is no farm or boundary yet, it SHALL say so and still show the machines.

#### Scenario: Farm loaded
- **GIVEN** a farm with a boundary of 26,364.5 m²
- **WHEN** the dashboard loads
- **THEN** the boundary is drawn and its area is shown in m², hectares, acres and killa

#### Scenario: No boundary yet
- **WHEN** the farm has not been walked
- **THEN** the dashboard says that no boundary has been recorded

### Requirement: Choose a season plan
The dashboard SHALL list the plans and draw the sections of the chosen one. It SHALL first choose the newest plan whose dates include today in the farm's time zone, or else the newest plan. Archived plans SHALL appear only when asked for. If a plan was made with an older farm boundary version, that version SHALL be drawn and named.

#### Scenario: Plan without dates
- **GIVEN** the only plan is "rabi-test" with no dates
- **WHEN** the dashboard loads
- **THEN** "rabi-test" is chosen and its sections are drawn

#### Scenario: Older boundary
- **GIVEN** a plan made with boundary version 1 while version 2 is current
- **WHEN** that plan is chosen
- **THEN** version 1 is drawn with the plan and labelled as an older version

### Requirement: Sections and latest status
Each section SHALL be coloured by its current status, with a legend, and the status SHALL also be given in words. A section with no status SHALL be shown as "no status". Selecting a section SHALL show its name, crop, purpose, area in every unit, share of the farm, and current status with its date. Removed sections SHALL NOT be drawn.

#### Scenario: Sown section
- **GIVEN** section "rectangle" of 7,463.5 m² with status sown
- **WHEN** it is selected
- **THEN** its details show "sown" with its date, its area in every unit, and its share of the farm as given by the server

#### Scenario: Removed section
- **WHEN** a plan contains a removed section
- **THEN** that section is not drawn

### Requirement: Status history of a section
A selected section SHALL offer its full status history in the server's order, with happened and entered times in the farm's time zone and any notes. Retracted entries SHALL be shown as retracted, not hidden.

#### Scenario: Corrected mistake
- **GIVEN** "harvested" was entered by mistake and retracted
- **WHEN** the history is opened
- **THEN** "harvested" is shown marked as retracted

### Requirement: Freshness of farm data
Farm, plan and section data SHALL be loaded when the dashboard opens, when its tab becomes visible again, and when the user asks to refresh. The time of the last successful load SHALL be shown. If a refresh fails, the earlier data SHALL stay with its time.

#### Scenario: Status changed on the phone
- **GIVEN** the dashboard is open
- **WHEN** a new status is synced from the phone and the user refreshes
- **THEN** the section's colour and status change
