# Tasks

Start only after `android-tracking-app` is built and archived (see proposal.md).

## 1. Boundary walks (spec phone-boundary-walk)

- [x] 1.1 Add the `walk` table with a Room migration (design D2, Migration Plan) and verify with a Robolectric migration test that existing points survive the update
- [x] 1.2 Implement start, finish and abandon (design D1: tag points, start recording if off and stop it again if the walk started it), and verify with unit tests that only points between start and finish carry the walk ID
- [x] 1.3 Add the walk-finish sync step (only when no walk point is unsent, `point_count` = points not rejected, retry on walk_incomplete and network errors, REFUSED on 422, FAILED on other 4xx) and verify each case with MockWebServer, including the 299-of-300 scenario
- [ ] 1.4 Build the Walk screen (path, point count, accuracy, distance to start, bund reminder) and the Walks list with states, areas and use, and verify on the phone by walking a small loop

## 2. Map (design D5)

- [ ] 2.1 Add MapLibre and a map composable with the OpenFreeMap style, OSM attribution, and GeoJSON layers for paths, polygons and crossing markers, and verify on the phone that a walk result draws with tiles online and on a plain background in airplane mode
- [ ] 2.2 Build the Walk result screen (polygon, every area unit from the server, total, clean and flagged counts) and refusals (reason, crossing marked), and verify with a stored server response and on the phone

## 3. Planning queue (spec phone-planning)

- [x] 3.1 Add the `outbox` and `cache` tables (migration) and the send rules from design D3 (order, `needs` and `creates`, waiting for walks, BLOCKED propagation, discard with dependents), and verify with unit tests for the plan → section → event order, the section-waits-for-walk case and the refused-section-blocks-event case
- [x] 3.2 Implement outcome handling for queued edits (200/201 done, retries, 401, other 4xx refused with error details) and verify with MockWebServer, including section_overlap details and id_conflict
- [x] 3.3 Implement the cache refresh step and the offline view with unfinished edits laid over it (design D4), and verify by unit test that a cached plan shows its "as of" time plus waiting edits
- [ ] 3.4 Hide the planning screens without an admin token and build the Queue screen (waiting, blocked, refused, discard), and verify both spec scenarios by unit test

## 4. Planning screens (spec phone-planning)

- [ ] 4.1 Build the Farm screens (name, set the boundary from a finished walk, boundary versions) and verify against MockWebServer and on the phone
- [ ] 4.2 Build the Plans and Plan screens (create with `YYYY-YY` and calendar dates, copy with computed section IDs, edit, archive, show archived) and verify the date and copy-ID rules by unit test
- [ ] 4.3 Build the Section screens (add from a walk with crop and purpose, edit, re-walk, remove, status history, record an event with backdating in the farm's time zone, retract) and verify the Asia/Kolkata backdating scenario and the no-future rule by unit test

## 5. Integration checks

- [ ] 5.1 Run the phone against the backend on the PC (`DATABASE_URL` pointed at a Neon branch that is not production) and verify a walk, a farm boundary, a plan, a section and a status event all appear through the API
- [ ] 5.2 Field test on the Moto G45 against production: walk a measured rectangle and record the server's area against the measured one; walk with airplane mode on, then sync; set up a plan with two neighbouring sections and status events; write the results into `android/README.md`

## 6. Diagrams

- [ ] 6.1 Update `docs/diagrams/06-android-walks-planning.md`, `01-system-overview.md` and `docs/diagrams/README.md` to match what was built, remove the PLANNED banner, and verify the Mermaid renders on GitHub in the PR

## Workflow follow-up

- Archive the change with `/openspec-archive-change` once the PR is merged and the diagrams match.
