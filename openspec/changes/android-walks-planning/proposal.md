# Proposal

## Why

Change 2 gave the server boundary walks, the farm boundary, season plans, sections and
their status, all designed to be fed from the phone. Change `android-tracking-app` gives the
phone GPS recording and reliable point sync. This change adds the rest of the phone app:
walking boundaries and managing the farm's plans in the field, offline when needed.

It is a separate change from `android-tracking-app` so that tracking can be built, field
tested and archived first. **It depends on that change being built**: it reuses its point
table, recording service, sync engine, token store and API client, and its specs refer to
the phone-setup, phone-gps-recording and phone-point-sync specs.

## What Changes

No backend changes: the app uses the planning and walk APIs exactly as specified in
`openspec/specs/` and `backend/README.md`.

- **Boundary walks.** "Start walk" tags every new point with a fresh walk ID; "Finish walk"
  fixes the walk's point count. When all of its points have synced, the phone finishes the
  walk on the server, retrying after `walk_incomplete`. The result (shape on a map, area in
  m², hectares, acres, killa, and bigha if set) or the reason it was refused (too small,
  crosses itself, and where) is shown. A finished walk can then become the farm boundary, a
  new section, or a section's new boundary.
- **Map.** Walk paths, the farm boundary and sections are drawn on OpenStreetMap-based tiles
  with MapLibre (both free and open source). The map is a helper: without tiles (offline)
  the shapes still draw on a plain background.
- **Planning on the phone (admin token).** Create or rename the farm; create, copy, edit and
  archive season plans; add, edit, re-walk and remove sections; record status events
  (backdating allowed) and retract mistakes. Every edit gets a client UUID and goes into a
  queue on the phone, so it works offline and is safe to retry. Edits that the server
  refuses (for example `section_overlap`) are shown with the server's reason; edits that
  depend on a refused one are held instead of failing blindly. The last data read from the
  server is kept for viewing offline.

## Capabilities

### New Capabilities
- `phone-boundary-walk`: starting and finishing a walk on the phone, the exact point count
  sent, retrying `walk_incomplete`, and showing the result or refusal.
- `phone-planning`: the planning edits the phone can make with the admin token, the offline
  edit queue with client UUIDs, dependencies between queued edits, handling refusals, and
  viewing the last server data offline.

### Modified Capabilities
None. The phone specs from `android-tracking-app` are used as they are (they are archived
before this change is built), and so are the backend specs.

## Impact

- **Code:** `android/` only: new tables (walk, planning queue, cache), sync steps, screens and
  the map.
- **Dependencies (free and open source):** MapLibre Native Android. Map tiles from
  OpenFreeMap, a free OpenStreetMap-based service with no key. No Google Maps.
- **Backend:** none.
- **Docs:** `docs/diagrams/` gets `06-android-walks-planning.md` (marked **PLANNED**), and the
  diagrams `README.md` and `01-system-overview.md` list it. When the change is archived the
  PLANNED banner is removed and the diagrams are checked against the code.
