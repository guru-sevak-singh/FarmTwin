# Design

## Context

This builds on change 1 (`backend-tracking-core`): the same FastAPI app, synchronous
SQLAlchemy Core with psycopg (D2 there), Alembic migrations, `farmtwin-admin`, the
quality engine and the Neon test-branch fixtures. The specs here define the behaviour,
and the proposal's four review questions are built in as stated there.

Constraints:
- Phone GPS is usually accurate to 3–5 m, and a single walk can have spikes.
- The phone is often offline, so every write must be safe to retry.
- Raw data (points, walks, boundary versions, status events) is never modified.

## Goals / Non-Goals

**Goals:**
- Geometry rules (inside the farm, no overlap, shared edges) are enforced on the server in one place, with measurable tolerances.
- Every area is reproducible from stored raw data.
- Every write is idempotent by a client-generated UUID, so phone outboxes can retry freely.

**Non-Goals:**
- Drawing or editing boundaries by hand in the dashboard. Phase 1 uses walks only.
- More than one farm in the API. The schema allows it later.
- Terrain or 3D: the dashboard's job (change 4).
- Automatic status changes, for example from machine activity.

## Decisions

Each decision gives a one-line reason, then the alternatives considered.

### D1. Storage is `geography(Polygon, 4326)`, and geometry work happens in the farm's UTM zone
Boundaries are stored as WGS84 geography. Snapping, trimming and overlap tests run after
`ST_Transform` to the UTM zone of the farm's centroid (for example EPSG:32643 for most of
Punjab), and the results are transformed back.
- **Reason:** tolerances such as "4 m" need metric coordinates. UTM distortion across one farm is under 0.1%, so a 4 m tolerance stays 4 m.
- **Alternatives:** geography-only functions, which lack ST_Snap and most overlay operations; a fixed projection for all of India, which distorts more at the edges.

### D2. Areas use the ellipsoid: `ST_Area(geography)`, cross-checked in tests with pyproj `Geod.polygon_area_perimeter`
Areas are stored as `area_m2` on each boundary row when it is created (boundaries never change), and unit conversions happen on output.
- **Reason:** PostGIS computes geography areas on the spheroid, and an independent check with pyproj catches any silent fallback to a sphere (about 0.3% error).

### D3. Walk polygons: clean points → de-jitter → ring → strict validity
1. Take the walk's points with no flags, in `(recorded_at, id)` order.
2. Drop each point within 0.5 m of the previously kept one. Standing still produces a cloud of points that adds fake zigzags.
3. Close the ring and normalise it to counter-clockwise.
4. If `ST_IsValid` fails, return `ST_IsValidDetail`'s location as `walk_self_intersecting`. Never call `ST_MakeValid`.

The result is stored in `walk(id, device_id, point_count, polygon, area_m2, finished_at)`. The finish request is checked against the stored point count, so a polygon is never built from a partial upload.
- **Reason:** the shape comes only from trustworthy points, and anything that would need guessing is refused, so the farmer re-walks instead of getting a silently wrong area.
- **Alternatives:**
  - `ST_MakeValid` or a convex hull: silently changes the area.
  - Douglas–Peucker simplification: biases the area inward. It may be added later as an option.

### D4. Snapping and trimming of sections (spec field-sections)
In UTM coordinates:
1. `ST_Snap(new, ST_Union(farm ring, other active sections' rings), snap)`.
2. Overlaps with other sections, and parts outside the farm, are trimmed only where they are *thin*: a region is trimmed if `ST_Buffer(region, -snap/2)` is empty, meaning no point in it is more than snap/2 from its edge.
3. Anything thicker is a real error: `section_overlap` or `section_outside_farm`, with its area.
4. Final strict checks: `ST_Within(new, ST_Buffer(farm, 0.01))` and an overlap area ≤ 0.01 m² with each neighbour. The 1 cm and 0.01 m² absorb floating-point noise only.
- **Reason:** vertex snapping alone leaves slivers wherever the existing edge has bends between snapped vertices. Trimming only thin regions fixes those without ever hiding a real overlap.
- **Alternatives:** keep the 0.5 m tolerance (question 1 in the proposal), which rejects most real walks; or let the user draw shared edges, which needs a drawing UI (not Phase 1).

### D5. Idempotent writes with client UUIDs
Every create takes the client's `id` as the primary key:
- the same `id` with the same content returns the existing row, with status 200;
- the same `id` with different content returns 409 `id_conflict`, and the stored row is unchanged.

Updates (PATCH) carry the full new values for the fields they change, so applying one twice gives the same result.
- **Reason:** matches the point upload (change 1), so the phone uses one outbox for everything.

### D6. Deterministic IDs for copied sections: `uuid5(new_plan_id, str(source_section_id))`
- **Reason:** a retried copy request produces the same section IDs, so it's idempotent without extra bookkeeping.

### D7. Append-only tables are protected by triggers, like gps_point
`walk` (after finish), `farm_boundary`, `section_boundary` and `section_status_event` reject UPDATE and DELETE with a trigger. `walk` allows exactly one update, from unfinished to finished. A partial unique index on `section_status_event(retracts)` makes a second retraction of the same event impossible.
- **Reason:** "never modified" is enforced by the database, as in change 1 D4.

### D8. Tables
- `farm(id, name, timezone)`
- `farm_boundary(id, farm_id, version, walk_id, geog, area_m2, created_at)`: unique `(farm_id, version)`.
- `season_plan(id, farm_id, farm_boundary_id, agricultural_year, season_type, name, start_date, end_date, archived, created_at, source_plan_id)`
- `section(id, plan_id, name, crop, purpose, current_boundary_id, removed_at, created_at)`
- `section_boundary(id, section_id, walk_id, geog, area_m2, created_at)`, with a GiST index on `geog`.
- `section_status_event(id, section_id, kind, status, retracts, happened_at, entered_at, received_at, note)`
- `gps_point.walk_id` (nullable uuid, indexed). Adding a column is allowed; existing rows are not touched.
- New settings: `snap_distance_m` (4), `walk_speed_limit_kmh` (15), `bigha_m2` (null).

### D9. The walk speed limit goes into the existing quality engine through its speed-limit callback
Points with a `walk_id` get the walk limit. The engine itself is unchanged.
- **Reason:** the engine was designed so limits come from the caller (change 1 D7), so its order-independence guarantees still hold.

### D10. Auth: planning endpoints accept a device *or* admin token (proposal question 2)
A new dependency, `require_device_or_admin`. Device-only endpoints (point upload) and admin-only endpoints (history) are unchanged.

### D11. Plan activity in the farm's time zone: `(t AT TIME ZONE farm.timezone)::date BETWEEN start_date AND COALESCE(end_date, 'infinity')`
- **Reason:** farmers think in local dates. The time zone comes from the farm row, not from code.

### D12. Locating points uses each section's **current** boundary
Earlier boundary versions are history and audit, not time-dependent shapes.
- **Reason:** a re-walk almost always corrects a bad walk rather than recording a real change of the field. If real boundary changes over time are needed later, they can be added without changing the stored data.

## Risks / Trade-offs

- **[Snapping moves vertices by up to 4 m, so a section's area changes from its raw walk]** → The raw walk and its own area stay available. The response shows both areas, so a large difference is visible.
- **[A thin real strip, under 4 m wide, could be trimmed as a sliver]** → The snap distance is configurable. Trimming only applies between sections of the same plan and at the farm edge, and the trimmed area is reported.
- **[ST_Snap and overlay edge cases (near-collinear vertices)]** → Hypothesis-based geometry tests on random shared-edge layouts, plus the strict final checks (D4 step 4), which refuse rather than store anything invalid.
- **[An offline phone may sync a section that now overlaps one added from elsewhere]** → The server rejects it with a clear error, and the phone shows it for the user to fix. Nothing is merged silently.
- **[An area tolerance of ±5% (Phase 1 acceptance) depends on walking along the bund centre]** → That's documented for change 3 as guidance in the phone app.

## Migration Plan

One additive Alembic migration (0002). Existing tables gain only the nullable
`gps_point.walk_id` and three settings columns with defaults. Rollback is
`alembic downgrade 0001`, which drops only the new objects.

## Open Questions

- The UTM zone is derived from the farm centroid. A farm straddling a zone boundary
  (near 72°E or 78°E in India) still works, with distortion under 0.1%. Nothing to decide now.
