# Proposal

## Why

Change 1 records *where* machines go. FarmTwin also needs to know *what the land is*:
the farm's outline, how it is split into sections each season, what grows in each
section and what stage it is at. The phone app (change 3) and the dashboard (change 4)
both build on this. Area accuracy depends on geometry rules being enforced on the
server, so this belongs in the backend before any user interface.

## Decisions taken at review

1. **Section tolerance stays at 0.5 m, with no snapping.** This is a prototype. Boundaries
   are stored exactly as walked. Because phone GPS is usually off by 3–5 m, neighbouring
   sections walked along the same bund may be rejected as overlapping; that is accepted for
   now. The tolerance is a setting, so it can be raised without a code change, and snapping
   can come later as its own change.
2. **Only the admin edits planning data**, from the dashboard or from the phone. Every
   farm, plan, section and status endpoint needs the admin token; device tokens are refused.
   The phone signs in with the admin token for planning, and keeps using its device token
   for GPS uploads and boundary walks.
3. **A plan with no start date is a draft** and is never used for point lookup. Plan dates
   are calendar dates in the farm's time zone (Asia/Kolkata).
4. **Copied sections start blank:** no status events, so their current status is "none
   yet". Nothing is filled in automatically.

## What Changes

- **Boundary walks.** The phone tags the points it records during a walk with a
  walk ID. When the walk is finished, the server builds the polygon from that walk's
  **clean** points, checked against a walking-speed limit. It rejects a walk whose points
  have not all arrived yet, or that crosses itself. The raw walk stays linked to the
  polygon it produced.
- **Farm.** One farm with a boundary that keeps every version. Re-walking adds a new
  version; old versions are never changed or deleted.
- **Season plans.** Agricultural year (`YYYY-YY`), season type (rabi, kharif, zaid,
  other), name, optional start and end dates. A plan can be created empty or copied
  from any earlier plan. A copy takes the sections (boundaries, crops, purposes) but
  not their statuses, and copying never changes the original. Any number of plans per
  year, and plans may overlap in time.
- **Sections.** Each has its own boundary (a walk, stored unchanged), a crop name and a
  purpose (cash crop, animal fodder, household vegetables, other). A section must lie
  inside the farm boundary its plan was checked against, and must not overlap other
  sections of the same plan, apart from strips no wider than the 0.5 m tolerance.
  Replacing a section's boundary keeps the old one in its history.
- **Section status log.** Append-only events (planned, land_preparation, sown,
  growing, harvesting, harvested, fallow), each with `happened_at` (may be backdated),
  `entered_at` and an optional note. Statuses may come in any order. A mistaken event
  is corrected by a **retract** event; the mistake stays visible in the history. The
  current status is the latest event by `happened_at` that has not been retracted.
- **Areas and units.** All areas are geodesic, in m², and computed from boundaries,
  never typed by hand. A section's share of the farm is derived. The API shows areas
  in m², hectares, acres and killa (1 killa = 1 acre), plus bigha once a bigha size
  is configured; until then bigha is not shown.
- **Point location.** For a point, list the section(s) it falls in, in every plan
  that was active at the point's recorded time (plans may overlap, so there can be
  more than one).
- **Works offline.** Every create or change is sent with a client-generated UUID and
  is idempotent, so the phone can queue planning edits offline and sync them later
  exactly like GPS points.

## Capabilities

### New Capabilities

- `boundary-walk`: finishing a walk and building a valid polygon from its clean points.
- `farm-boundary`: the farm and its boundary versions.
- `season-planning`: season plans, including creating, copying, editing dates and
  archiving.
- `field-sections`: sections, their boundaries and geometry rules (containment and no
  overlap, within the section tolerance), crops and purposes.
- `section-status`: the append-only status log, retractions and the current status.
- `area-units`: geodesic areas, percentages and display units, including a
  configurable bigha.
- `point-location`: which section(s) a GPS point falls in at its recorded time.

### Modified Capabilities

- `gps-ingestion`: a point may carry an optional `walk_id`, stored as raw data. Additive:
  existing clients are unaffected.
- `gps-quality`: points with a `walk_id` are checked against the walk speed limit
  (default 15 km/h), which the admin command can set.

## Impact

- **Code:** `backend/` gets a new migration (farm, farm_boundary, walk, season_plan,
  section, section_boundary, section_status_event, `gps_point.walk_id`, plus the section
  tolerance, walk speed limit and bigha settings), services, API routes, admin commands
  (`settings set --section-tolerance-m`, `--walk-speed-limit-kmh`, `--bigha-m2`) and tests.
- **API:** additive only. The upload endpoint accepts an optional `walk_id` per point.
  New `POST /api/device/walks/{id}/finish` (device token), and admin-token
  `/api/farm…`, `/api/plans…`, `/api/sections…` and `/api/locate` endpoints.
- **Dependencies:** none new. PostGIS does the geometry work and pyproj the geodesic
  areas.
- **Changes 3 and 4** build against this API. Change 3 needs an admin sign-in screen
  on the phone for planning.
