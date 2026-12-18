# Tasks

## 1. Schema and settings

- [x] 1.1 Write Alembic migration 0002: the farm, farm_boundary, walk, season_plan, section, section_boundary and section_status_event tables; the append-only triggers (D7); `gps_point.walk_id`; the new settings columns (D8). Verify that upgrade and downgrade to 0001 both succeed on the test branch, and that a test proves UPDATE and DELETE on append-only tables raise errors
- [x] 1.2 Extend `farmtwin-admin settings set` with `--section-tolerance-m`, `--walk-speed-limit-kmh` and `--bigha-m2` (and a way to unset bigha); verify with CLI tests and `settings show`

## 2. Walks

- [ ] 2.1 Accept and store the optional `walk_id` on point upload, with rejection reason `walk_id_invalid` (gps-ingestion delta); verify ingestion tests, including that old payloads are unaffected
- [ ] 2.2 Apply the walk speed limit through the quality speed-limit callback (D9, gps-quality delta), and recompute walk-point flags when it changes; verify the walk-spike scenario and that the order-independence property test still passes
- [ ] 2.3 Implement `POST /api/device/walks/{id}/finish` with the device token only (point-count check, clean-point ring, de-jitter, strict validity, self-intersection location, idempotent result) per D3; verify every boundary-walk scenario, including a 100 m square within ±5% with spikes present

## 3. Areas and units

- [ ] 3.1 Implement the area objects (m², ha, acres, killa, optional bigha) and `GET /api/units`; verify the known-square test against pyproj and the bigha configured and unconfigured scenarios

## 4. Farm and plans

- [ ] 4.1 Implement `PUT/GET /api/farm` and `POST/GET /api/farm/boundaries` (versions, idempotent by id, walk_not_finished); verify the farm-boundary scenarios
- [ ] 4.2 Put every planning endpoint behind the existing admin-token dependency (D10), and implement plan create, list, read and patch/archive with agricultural-year validation; verify the season-planning scenarios except copying, including that a device token gets 401
- [ ] 4.3 Implement plan copying with deterministic section IDs (D6); verify that the copy has identical sections and no events, the source is unchanged byte for byte, and a retried copy returns the same IDs

## 5. Sections and geometry rules

- [ ] 5.1 Implement adding, patching, re-walking and removing sections, with boundary history and id_conflict handling (D5); verify the add, edit, re-walk and remove scenarios of field-sections
- [ ] 5.2 Implement the width-tolerance checks in UTM (D1, D4): outside-farm and overlap regions accepted only when nowhere wider than `section_tolerance_m`, boundaries stored unchanged; verify a neighbour walked 0.3 m into a section is accepted, a shared bund walked 2–3 m apart is rejected with section_overlap and its area, a 200 m × 0.3 m strip is accepted while a short 2 m-deep overlap is rejected, and an outside-farm walk is rejected; verify raising the tolerance with the admin command changes the outcome without a code change
- [ ] 5.3 Add Hypothesis geometry tests: random grids of neighbouring sections whose edges are offset by less than the tolerance are all accepted, random overlaps deeper than the tolerance are always rejected, and stored boundaries always equal their walk polygons; verify at least 100 examples pass

## 6. Status log

- [ ] 6.1 Implement status and retract events, current status (ties broken by entered_at, then id), future check, already_retracted, and the history endpoint; verify every section-status scenario, including late entry of an earlier event

## 7. Point location

- [ ] 7.1 Implement `GET /api/locate` (point_id or lat/lon/at) with active-plan rules in the farm's time zone (D11) and current boundaries (D12); verify the point-location scenarios, including the 00:30 IST date edge and a point on a shared edge

## 8. Docs and integration

- [ ] 8.1 Update `backend/README.md` (API summary, new admin settings, the two tokens the phone needs, walking guidance for accurate areas and the 0.5 m tolerance); verify that the documented commands run as written
- [ ] 8.2 End-to-end check on the test branch: walk the farm, create a plan, add 3 neighbouring sections from synthetic walks whose shared edges differ by under 0.5 m, copy the plan, add status events, and locate points. Verify that the copied sections have no status, and that the areas add up to within 0.5% of the farm area minus paths
- [ ] 8.3 Update `docs/diagrams/04-farm-planning.md` (and 01-system-overview, 03-tracking-core where `walk_id` and the walk speed limit changed them) to match what was built, remove the PLANNED banner, and check every diagram renders on GitHub in the PR

## Workflow follow-up

- After review and approval of the implementation, archive with `/openspec-archive-change`.
- Next: propose change 3, `android-tracking-app`.
