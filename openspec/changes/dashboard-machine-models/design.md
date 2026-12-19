# Design

## Context

See proposal.md for why. Facts that shape the approach:

- `dashboard/src/map/scene.ts` draws one hard-coded tractor per device and slides it in a
  straight line to the newest point in 0.8 s. Map labels are placed at the newest point.
- The phone records one point per second and syncs about every 10 s, so points arrive in
  batches of about ten. With the present slide, wheels would turn for 0.8 s and rest for 9.
- `GET /api/machines` already returns `type`, which is free text set with
  `farmtwin-admin machine create --type`. There is no command that changes it later.
- The sample page's models are written in code for an old three.js release (r128), facing +z
  with +y up. The dashboard uses 0.187, with +y north and +z up.
- MapLibre redraws only when asked, and all 3D things share its camera.

## Goals / Non-Goals

**Goals:**
- The same ten models as on the sample page, on the real positions.
- Motion that comes only from recorded points and can be tested without a browser.

**Non-Goals:**
- Loading model files, physics, shadows, or predicting where a machine goes next.
- Changing how points, flags or ages are handled.

## Decisions

### D1. Models stay code, not files
The shapes move into `src/map/drawings.ts`, as functions filling a group and listing its moving
parts (wheels with their radius, steered wheels, a tick function, an optional trolley). They
sit in one parent group that turns them to the map's axes, so the shapes are copied unchanged.
Colours lose the sample page's manual conversion, because this three.js version does it.
*Alternative:* free downloaded models. They would come from different authors in different
styles, few farm tools exist, each licence needs tracking, and their wheels may not be
separate parts.

### D2. Type to model in one table
A pure function lower-cases the type, drops spaces, hyphens and underscores, and looks it up
in a table of names and other names (for example "rotovator" and "rotary tiller", "plow",
"combine", "trailer"). Anything else gives the tractor. No backend change or new field.
*Alternative:* guessing from the machine's name; rejected, as names like "Swaraj 855" say
nothing and a wrong guess misleads.

### D3. Motion is a pure path, drawn per frame
`src/map/motion.ts` has no three.js and no clock of its own:
- `route`: from where the model is drawn now, through the clean points newer than the one it
  last reached, to the newest. Each leg lasts its recorded time. If the total is over 10 s,
  all legs shrink by the same factor. A gap over 120 s cuts everything before it.
- `poseAt(route, time)`: position, heading, distance driven since the last frame, turn rate
  and whether it is driving.

New points arriving mid-drive, or a changed flag, rebuild the route from the drawn position.
Positions are the same local metres as today (64-bit projection, then the difference), and
the last pose is the newest point itself, not a computed value.
*Alternative:* smoothing the path with a curve looks softer, but draws places the machine was
not at, which breaks the accuracy rule.

### D4. Moving or wandering
A leg counts as driving if the speed of its end point is at least 0.5 m/s; if the phone sent
no speed, distance divided by time is used. On other legs the position still changes, but
heading and parts are frozen. 0.5 m/s is 1.8 km/h: below walking pace and slow field work,
above typical wander. It is one constant, checked against real points in task 4.3.
Heading changes are eased over about half a second so corners don't snap; position is not.

### D5. Size and wheels
The scale rule stays (at least 42 px), using each model's own length. Wheel angle is drawn
distance / (radius x scale), so wheels match the ground at any zoom. The trolley follows its
hitch with a simple pull: each frame its angle moves towards the hitch by the distance driven.

### D6. Labels and circle
The accuracy circle goes to the newest point at once. Labels are kept between updates rather
than rebuilt, and the scene gives each its model's position when a frame is drawn, so a label
does not run ahead of its model, and lifts it just above the model's roof. Trails are drawn
before the models, so a machine covers the line it stands on.

### D7. Cost
Frames are requested only while something is driving. Parts that never move
against each other are merged into one shape per colour, so a machine costs tens of draw calls
instead of hundreds. Shapes and materials are shared between models of the same kind; each machine has its own paint, so it can turn
grey. Removed or swapped models free their own materials.

## Risks / Trade-offs

- [The model is up to about 10 s behind the newest point] → the circle and trail are already
  at the newest point, the label shows its time, and the spec caps the delay.
- [A spinning blade or spray could be read as "working"] → the note in the live panel; parts
  move only while driving.
- [A machine created with the wrong type shows the wrong model, and no command changes a type]
  → create machines with the right type; a "set-type" command would be a separate backend
  change if it is needed.
- [GPS wander with a false speed could turn a parked tractor] → threshold D4, checked with
  real points.
- [Many small shapes on a weak computer] → shared shapes; measured in task 4.2.
- [`dashboard-3d` is not archived, so its specs are not in `openspec/specs/` yet] → this change
  only adds a new capability; archive `dashboard-3d` first.

## Migration Plan

It ships with the static site; there is no data or setting to change. Rollback is going back
to the previous version of `dashboard/`.
