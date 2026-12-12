# Proposal

> **Draft for review: written overnight, not yet approved.** The defaults you approved
> earlier are built in. Four points below need your answer, because phone GPS
> behaves in ways that make the earlier defaults risky. Each one says what the
> draft currently assumes.

## Questions to answer before approval

1. **Shared edges between sections (this revisits the 0.5 m tolerance).** Phone GPS is
   usually off by 3–5 m. If you walk the same bund twice (once for each
   neighbouring section), the two lines will typically be 1–5 m apart. With a 0.5 m
   tolerance, most real neighbouring sections would be rejected as overlapping.
   - **Draft assumes:** **snapping**. When a newly walked boundary passes within the
     snap distance (default **4 m**, configurable) of an existing section edge or the
     farm boundary, those vertices are moved onto the existing edge. The section is
     then checked strictly: no overlap, and inside the farm. Neighbours then share
     exactly the same edge, with no gaps or slivers. The raw walk is always kept.
   - Alternative: keep the 0.5 m tolerance and accept that many walks will be rejected.
2. **Who may edit plans, sections and statuses.** You approved forms on the phone, so
   the phone must be allowed to write planning data.
   - **Draft assumes:** any registered, active **device token** may create and edit
     planning data (devices are registered by you, by hand). The dashboard's admin
     token may read everything, and also write, for corrections.
3. **When a season plan counts as "active" for "which section is this point in?".**
   - **Draft assumes:** a plan has an optional start date and an optional end date,
     as calendar dates in the farm's time zone (Asia/Kolkata). The end may be left
     open. A plan with **no start date** is a draft: it is never used for point
     lookup until a start date is set.
4. **What a copied plan's sections start with.** Statuses are not copied.
   - **Draft assumes:** copied sections start with **no status events**, and their
     current status shows as "none yet". Nothing is filled in automatically.

## Why

Change 1 records *where* machines go. FarmTwin also needs to know *what the land is*:
the farm's outline, how it is split into sections each season, what grows in each
section and what stage it is at. The phone app (change 3) and the dashboard (change 4)
both build on this. Area accuracy depends on geometry rules being enforced on the
server, so this belongs in the backend before any user interface.

## What Changes

- **Boundary walks.** The phone tags the points it records during a walk with a
  walk ID. When the walk is finished, the server builds the polygon from that walk's
  **clean** points. It rejects a walk whose points have not all arrived yet, or that
  crosses itself. The raw walk stays linked to the polygon it produced.
- **Farm.** One farm with a boundary that keeps every version. Re-walking adds a new
  version; old versions are never changed or deleted.
- **Season plans.** Agricultural year (`YYYY-YY`), season type (rabi, kharif, zaid,
  other), name, optional start and end dates. A plan can be created empty or copied
  from any earlier plan. A copy takes the sections (boundaries, crops, purposes) but
  not their statuses, and copying never changes the original. Any number of plans per
  year, and plans may overlap in time.
- **Sections.** Each has its own boundary, a crop name and a purpose (cash crop,
  animal fodder, household vegetables, other). A section must lie inside the farm
  boundary its plan was checked against, and must not overlap other sections of the
  same plan. Snapping to nearby edges happens first (question 1). Replacing a
  section's boundary keeps the old one in its history.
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

- `boundary-walk`: tagging points with a walk, finishing a walk, and building a valid
  polygon from its clean points.
- `farm-boundary`: the farm and its boundary versions.
- `season-planning`: season plans, including creating, copying, editing dates and
  archiving.
- `field-sections`: sections, their boundaries and geometry rules (snapping,
  containment, no overlap), crops and purposes.
- `section-status`: the append-only status log, retractions and the current status.
- `area-units`: geodesic areas, percentages and display units, including a
  configurable bigha.
- `point-location`: which section(s) a GPS point falls in at its recorded time.

### Modified Capabilities

None. Change 1 (`backend-tracking-core`) has not been archived yet, so its
capabilities are not in `openspec/specs/` yet. The one addition to the upload payload
(an optional `walk_id` on each point) is specified in `boundary-walk`. It is additive:
existing clients are unaffected.

## Impact

- **Code:** `backend/` gets a new migration (farm, farm_boundary, walk, season_plan,
  section, section_boundary, section_status_event, plus the snap distance and bigha
  settings), services, API routes, admin commands (`settings set --bigha-m2`,
  `--snap-distance-m`) and tests.
- **API:** additive only. The upload endpoint accepts an optional `walk_id` per point.
  New `/api/farm…`, `/api/plans…`, `/api/sections…` and `/api/locate` endpoints.
- **Dependencies:** none new. PostGIS does the geometry work and pyproj the geodesic
  areas.
- **Changes 3 and 4** build against this API.
