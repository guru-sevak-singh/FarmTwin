# Proposal

## Why

The backend holds live positions, track history, the farm boundary and season plans, and the
phone now fills them with real data, but there is no way to see any of it on a computer. The
web dashboard is the last missing piece of Phase 1.

## What Changes

- **A new web dashboard** in `dashboard/` (React + three.js): a tiltable 3D map of the farm
  in the browser. It is **view only**: every change to the farm is still made on the phone.
- **Live machines.** Each phone ("tractor") appears as a 3D marker at its last clean
  position and moves when new points arrive, with the time of that position always shown.
- **Track history.** Choose a machine or device and a time range in the farm's time zone, see
  the clean track or every raw point with its quality flags, and click a point for its details
  and the section it was in.
- **Farm, plans and sections.** The farm boundary, a season plan's sections coloured by their
  latest status, and each section's crop, area, share of the farm and status history.
- **Sign-in with the existing admin token.** The token is typed in by the user, checked
  against the server, and never built into the website or put in a web address.
- **Hosting.** A free Render static site, separate from the backend, so the page opens at
  once and can say "server is waking up" while the sleeping backend starts.
- **One small backend change.** The backend allows the dashboard's web address to read the
  API from a browser (CORS). Today browsers would block it. No endpoint, database or phone
  behaviour changes.

Not in this change: editing from the dashboard, track playback, terrain and satellite
imagery (no suitable free source checked), user accounts, and a phone-sized layout.

## Capabilities

### New Capabilities
- `dashboard-access`: signing in with the admin token, where it is kept, signing out, and
  what the user sees while the server is asleep or unreachable.
- `dashboard-live-view`: machine markers, the recent trail, following the live feed, and
  catching up after a lost connection.
- `dashboard-track-history`: choosing and loading a past track, clean and raw views, gaps,
  and point details.
- `dashboard-farm-view`: the map, the farm boundary, plans, sections and their status.

### Modified Capabilities
- `api-access`: adds a requirement for which websites may call the API from a browser.
  Existing requirements do not change.

## Impact

- **Code:** new `dashboard/`; in `backend/`, one new setting and the CORS middleware, with
  tests. Merging the backend part redeploys the backend on Render.
- **APIs used, unchanged:** `/health`, `/api/live`, `/api/latest`, `/api/devices`,
  `/api/machines`, `/api/history/points`, `/api/locate`, `/api/farm`, `/api/farm/boundaries`,
  `/api/plans`, `/api/plans/{id}`, `/api/sections/{id}/events`.
- **Dependencies (all free and open source):** React, three.js, MapLibre GL JS, Vite,
  TypeScript, Vitest, a Temporal polyfill for time zones. Map tiles from OpenFreeMap, the
  OpenStreetMap-based source the phone already uses. No Google Maps, no API keys.
- **Hosting:** a second, free service in `render.yaml`, and a new backend environment
  variable `FARMTWIN_DASHBOARD_ORIGINS`.
- **CI:** a new job that checks, tests and builds the dashboard.
- **Docs:** new `docs/diagrams/07-dashboard.md` (marked **PLANNED**); `01-system-overview.md`
  and the diagrams `README.md` list it. `CLAUDE.md` gets the dashboard commands.
