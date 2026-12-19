# Tasks

## 1. Which model

- [x] 1.1 Read `type` from `/api/machines` and add the type-to-model table (design D2), and verify by unit test: all ten types, letter case and spacing, other names, "other", and no machine
- [x] 1.2 List the types and their models in `dashboard/README.md`, with the `machine create --type` command, and verify with a test that every type in the table is listed there

## 2. Motion (pure code)

- [x] 2.1 Build the route and pose functions (design D3) and verify by unit test: a normal batch passes every point, a corner is not cut, an 8-minute backlog ends within 10 s, a gap over 120 s jumps, new points mid-drive, a flagged target, and the last pose equal to the newest point exactly
- [x] 2.2 Build heading and the moving-or-wandering rule (design D4) and verify by unit test: parked with random bearings keeps its heading, missing speed, missing bearing, and turning through north the short way

## 3. Models on the map

- [x] 3.1 Move the ten models into `dashboard/src/map/drawings.ts` (design D1) and verify by unit test that each builds, faces north at heading 0, and stands on the ground, and by eye against the sample page
- [x] 3.2 Draw them in the 3D layer with route, wheels, steering, trolley, scale, grey when inactive and reduced motion (design D5, D7), and verify by unit test that wheel angle matches distance, parts are still when parked or inactive, and a machine change swaps the model and frees the old one
- [x] 3.3 Keep labels with their models and the accuracy circle at the newest point (design D6), and verify in the browser during a drive
- [x] 3.4 Add the note about drawings to the live panel and verify with a component test

## 4. Checks together

- [x] 4.1 Run lint, all dashboard tests and the build, and verify that the existing live-view tests still pass unchanged
- [x] 4.2 With made-up data and all ten machines driving, verify in the browser: every model at close zoom and whole farm, live to inactive, no console errors, and that no frames are drawn once all have stopped; record the frame rate in `dashboard/README.md`
- [ ] 4.3 With the user: walk or drive with the phone and verify that the model follows the trail, stops when they stop, and does not turn while parked

## 5. Diagrams

- [ ] 5.1 Update section 7.6 of `docs/diagrams/07-dashboard.md` and `docs/diagrams/README.md` to match what was built, remove the PLANNED banner, and verify the Mermaid renders on GitHub in the PR

## Workflow follow-up

- Archive `dashboard-3d` first, then this change.
