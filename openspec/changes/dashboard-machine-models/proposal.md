# Proposal

## Why

The dashboard draws every machine as the same plain red tractor that slides for a moment each
time points arrive. The user looked through ten moving 3D models, made for FarmTwin on a
separate sample page, and wants them in the dashboard, so the farm looks alive and each
machine can be recognised.

## What Changes

- **Ten machine models** replace the single tractor: tractor, cultivator, rotavator, plough,
  seed drill, sprayer, mower, trolley, combine harvester, and a person with an axe. They are
  our own drawings made in code: free, with no files to download and no licence to track.
- **The right model for each machine**, chosen from the machine's existing type. No type
  match, or no machine: the tractor is shown.
- **Movement like a game, along the real track.** The model drives through the newly arrived
  GPS points at the pace they were recorded, instead of sliding straight to the last one.
  Wheels roll by the distance driven, front wheels steer, the trolley swings, the person walks.
- **Nothing pretended.** A machine that stopped stands still. Blades and spray move only to
  show what the machine is; the dashboard says that the phone cannot tell if they are on.

Not in this change: removing the map background (the "boundaries only" wish, still to be
planned), showing a machine on a past track, choosing a model on the phone, and sound.

## Capabilities

### New Capabilities
- `dashboard-machine-models`: which 3D model stands for a machine, how it moves and faces,
  and what its moving parts do and do not mean.

### Modified Capabilities

None. The rules in `dashboard-live-view` (exact position, never beyond the newest point,
inactive after 2 minutes) stay as they are, and this change keeps to them.

## Impact

- **Depends on** `dashboard-3d`, which is built but not yet merged or archived.
- **Code:** `dashboard/` only: new model and motion files, changes in the 3D layer, the map
  labels and the data handed to them. The dashboard starts reading the `type` that
  `GET /api/machines` already returns.
- **No change** to the backend, database, phone app, packages or hosting.
- **Docs:** `docs/diagrams/07-dashboard.md` gets section 7.6, marked **PLANNED**; the diagrams
  `README.md` mentions it; `dashboard/README.md` lists the machine types that have a model.
