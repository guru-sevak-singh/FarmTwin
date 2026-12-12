# Tasks

## 1. Schema and settings

- [ ] 1.1 Write Alembic migration 0002: the farm, farm_boundary, walk, season_plan, section, section_boundary and section_status_event tables; the append-only triggers (D7); `gps_point.walk_id`; the new settings columns (D8). Verify that upgrade and downgrade to 0001 both succeed on the test branch, and that a test proves UPDATE and DELETE on append-only tables raise errors
- [ ] 1.2 Extend `farmtwin-admin settings set` with `--snap-distance-m`, `--walk-speed-limit-kmh` and `--bigha-m2` (and a way to unset bigha); verify with CLI tests and `settings show`

## 2. Walks

- [ ] 2.1 Accept and store the optional `walk_id` on point upload, with rejection reason `walk_id_invalid`; verify ingestion tests, including that old payloads are unaffected
- [ ] 2.2 Apply the walk speed limit through the quality speed-limit callback (D9); verify the walk-spike scenario and that the order-independence property test still passes
- [ ] 2.3 Implement `POST /api/walks/{id}/finish` (point-count check, clean-point ring, de-jitter, strict validity, self-intersection location, idempotent result) per D3; verify every boundary-walk scenario, including a 100 m square within ±5% with spikes present

## 3. Areas and units

- [ ] 3.1 Implement the area objects (m², ha, acres, killa, optional bigha) and `GET /api/units`; verify the known-square test against pyproj and the bigha configured and unconfigured scenarios

## 4. Farm and plans

- [ ] 4.1 Implement `PUT/GET /api/farm` and `POST/GET /api/farm/boundaries` (versions, idempotent by id, walk_not_finished); verify the farm-boundary scenarios
- [ ] 4.2 Implement the device-or-admin auth dependency (D10) and plan create, list, read and patch/archive with agricultural-year validation; verify the season-planning scenarios except copying
- [ ] 4.3 Implement plan copying with deterministic section IDs (D6); verify that the copy has identical sections and no events, the source is unchanged byte for byte, and a retried copy returns the same IDs

## 5. Sections and geometry rules

- [ ] 5.1 Implement adding, patching, re-walking and removing sections, with boundary history and id_conflict handling (D5); verify the field-sections scenarios without snapping
- [ ] 5.2 Implement snapping and thin-sliver trimming in UTM (D1, D4) with the strict final checks; verify a shared bund walked 2–3 m apart ends with no overlap and a gap of at most 0.1 m, a deep overlap is rejected with its area, and an outside-farm walk is rejected
- [ ] 5.3 Add Hypothesis geometry tests: random grids of neighbouring sections walked with ±3 m noise are all accepted with zero overlap, and random deep overlaps are always rejected; verify at least 100 examples pass

## 6. Status log

- [ ] 6.1 Implement status and retract events, current status (ties broken by entered_at, then id), future check, already_retracted, and the history endpoint; verify every section-status scenario, including late entry of an earlier event

## 7. Point location

- [ ] 7.1 Implement `GET /api/locate` (point_id or lat/lon/at) with active-plan rules in the farm's time zone (D11) and current boundaries (D12); verify the point-location scenarios, including the 00:30 IST date edge and a point on a shared edge

## 8. Docs and integration

- [ ] 8.1 Update `backend/README.md` (API summary, new admin settings, walking guidance for accurate areas); verify that the documented commands run as written
- [ ] 8.2 End-to-end check on the test branch: walk the farm, create a plan, add 3 neighbouring sections from noisy synthetic walks, copy the plan, add status events, and locate points. Verify that the areas add up to within 0.5% of the farm area minus paths

## Workflow follow-up

- After review and approval of the implementation, archive with `/openspec-archive-change`.
- Next: propose change 3, `android-tracking-app`.
