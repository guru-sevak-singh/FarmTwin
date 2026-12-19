# Tasks

## 1. Backend: let the dashboard in (spec api-access)

- [x] 1.1 Add `FARMTWIN_DASHBOARD_ORIGINS` and the CORS middleware (design D2, D9), and verify with pytest: allowed origin with preflight, unknown origin, readable 401, no Origin header, and startup refused for `*` or a malformed entry
- [x] 1.2 Document the setting in `backend/README.md`, `backend/.env.example` and `render.yaml`, and verify that ruff and `uv run pytest -m "not slow"` pass

## 2. Project setup

- [x] 2.1 Create `dashboard/` with Vite, React, TypeScript (strict), lint and Vitest (design D10), and verify that `npm ci`, lint, test and build all pass
- [ ] 2.2 Add the CI job "Dashboard: checks, tests and build" and verify that it runs green in the PR
- [x] 2.3 Write `dashboard/README.md` (what each tool is, PowerShell commands, settings) and verify the commands work as written

## 3. Access and server state (spec dashboard-access)

- [x] 3.1 Build the API client (GET only, admin token header, error codes, timeouts) and the reachable / waking / unreachable state (design D7), and verify with a fake server: hanging, 503, network error, 401, and the 3-minute change
- [x] 3.2 Build sign-in, "Remember on this computer", sign-out and handling of a later 401 (design D3), and verify each spec scenario with component tests, including that the token never appears in a URL
- [x] 3.3 Add the hidden-tab pause and verify with fake timers that no request is sent after 5 minutes hidden and that it resumes when shown

## 4. Map, farm and plans (spec dashboard-farm-view)

- [x] 4.1 Implement the projection to local metres (design D5) and verify by unit test that points up to 5 km from the origin match 64-bit Mercator within 0.01 m after conversion to 32-bit
- [x] 4.2 Build the MapLibre map with OpenFreeMap, attribution, tilt, "whole farm" and a plain fallback background, and verify in the browser with tiles on and with the tile address blocked
- [x] 4.3 Draw the farm boundary and its details, and verify the no-farm, no-boundary and all-units cases with component tests
- [x] 4.4 Build the plan list, the first choice, archived plans and older boundary versions, and verify each rule by unit test, including a plan without dates and "today" in Asia/Kolkata
- [x] 4.5 Draw sections by status with a legend, and the section panel with its status history, and verify removed, no-status and retracted cases with component tests
- [x] 4.6 Add refresh on open, on tab return and on request with the "as of" time, and verify that a failed refresh keeps the earlier data

## 5. Live view and track history (specs dashboard-live-view, dashboard-track-history)

- [x] 5.1 Implement the point store (merge by ID, order, flags, marker choice, gaps) and verify by unit test: backlog, late point, impossible jump, flagged marker, and the same result for any arrival order
- [x] 5.2 Implement the live connection (subscribe then fetch, back-off, 75 s silence, 4401 rule; design D6) and verify with a fake socket, including a point that arrives both ways and a 10-minute gap
- [x] 5.3 Draw the machines, accuracy circles and trails in the three.js layer with ages and labels, and verify by unit test that the marker goes inactive after 2 minutes, and in the browser that a point on a boundary corner is drawn on it
- [ ] 5.4 Build track history (range picker in the farm's time zone, paging, progress, cancel, clean and raw, gaps; design D8, D9) and verify by unit test the Asia/Kolkata day, the 31-day limit, 25,000 points in 3 pages and a failure part way; record the size and load time of a real day's track in `dashboard/README.md`
- [x] 5.5 Build point details with the section lookup, and verify unknown values and the point-in-a-section case with component tests

## 6. Hosting and integration checks

- [x] 6.1 Add the static site to `render.yaml` with the Content-Security-Policy header (design D1, D3), write the Render steps in `dashboard/README.md`, and verify that a local production build served with that header has no blocked requests in the console
- [ ] 6.2 With the user: create the static site, set `FARMTWIN_DASHBOARD_ORIGINS`, and verify on the live site that sign-in works and that a cold start shows the waking message and then the farm
- [ ] 6.3 With the user: walk with the phone and verify that the marker moves live, that the farm shows 26,364.5 m² and section "rectangle" 7,463.5 m² (or the server's current values), and that today's track matches the walk
- [x] 6.4 Add the dashboard commands and status to `CLAUDE.md`, and verify they work as written

## 7. Diagrams

- [ ] 7.1 Update `docs/diagrams/07-dashboard.md`, `01-system-overview.md` and `docs/diagrams/README.md` to match what was built, remove the PLANNED banner, and verify the Mermaid renders on GitHub in the PR

## Workflow follow-up

- The user adds "Dashboard: checks, tests and build" to the required checks of the `main` ruleset on GitHub.
- Archive the change with `/openspec-archive-change` once the PR is merged and the diagrams match.
