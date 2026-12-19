# Design

## Context

See proposal.md for why. The facts in the existing code that shape this design:

- Every endpoint the dashboard needs exists, but the backend has **no CORS support**, so a
  browser page on another address cannot read its answers.
- `/api/live` takes the token in its first message and closes with 4401 for a wrong token
  **and** for a sign-in that took over 5 s. It is best-effort, with a ping every 30 s.
- Live points have the fields of history points **except `segment_start`**.
- `GET /api/plans/{id}` gives only the ID and version of the plan's farm boundary, and lists
  removed sections too (with `removed_at`). The polygon is in `GET /api/farm/boundaries`.
- Planning changes are not sent on the live feed.
- The backend sleeps after 15 minutes without incoming requests or WebSocket messages and
  takes up to about a minute to wake. While awake, it holds a database connection that also
  keeps Neon awake.

## Goals / Non-Goals

**Goals:**
- What is on the screen is what the server holds: right place, right time, right order.
- Few moving parts: a static website and the backend that already exists.

**Non-Goals:**
- A general GIS viewer, server-side rendering, or storing farm data in the browser.
- Computing areas, shares, flags or current status in the browser; the server does that.

## Decisions

### D1. A separate free static site on Render
`render.yaml` gets a second service, `farmtwin-dashboard` (`runtime: static`, root
`dashboard/`). Static sites don't sleep, so the page opens at once and can explain the wait
for the backend. It uses the account and GitHub link that already exist.
*Alternatives:* serving the files from FastAPI needs no CORS, but the page itself would sleep,
and the Python build would also need Node; GitHub Pages and Cloudflare Pages would also work,
but add a second place to look after.

### D2. CORS with an explicit list
New setting `FARMTWIN_DASHBOARD_ORIGINS`: a comma-separated list of exact origins, empty by
default. FastAPI's own CORS middleware allows those origins, method GET and the
`Authorization` header, without credentials (no cookies are used). A `*` or an entry that is
not an origin stops the server at startup with a clear error. The WebSocket needs no CORS: its
token check stays its protection. Local development adds `http://localhost:5173`.

### D3. The admin token in the browser
The user pastes it; `GET /api/farm` checks it (200 or 404 `farm_not_found` means accepted,
401 means refused). It is kept in `sessionStorage`, or in `localStorage` if "Remember on this
computer" is ticked. Anyone who can use that browser profile could then read it, and the token
can also change data, so remembering is off by default. The site's response headers include a
Content-Security-Policy that allows scripts only from the site itself, and connections only to
the backend and the tile server. *Alternative:* a login with cookies and a read-only token is
safer, but needs new backend concepts; Phase 1 has one user.

### D4. MapLibre for the map, three.js for what moves
MapLibre GL JS draws the OpenFreeMap background (the phone's style URL), the farm boundary and
the sections. A MapLibre custom 3D layer holds a three.js scene, sharing its camera, for the
machines, accuracy circles, trails and tracks. The machine is a simple tractor built from
three.js shapes, so there is no model file or licence to track. *Alternative:* three.js alone
would mean writing tile loading, labels and map controls ourselves.

### D5. One exact coordinate path
Graphics cards work in 32-bit numbers, which are too coarse for world coordinates (metres of
error). So each point is projected to Web Mercator in 64-bit, the farm's origin is subtracted,
and only the small difference, in metres at the origin, goes to three.js. Every point is
projected on its own, not with one flat scale, so it matches MapLibre's drawing across the
farm. Boundary sources use zero simplification and a maximum source zoom of 18 or more, which
keeps their rounding to about 2 cm. If the boundary is missing, the origin is the first position.
All heights are 0: GPS altitude is too rough to draw.

### D6. Live data: subscribe first, then fetch
Order on every (re)connect: open the socket, wait for `ready`, then fetch `/api/latest` and
the last hour of clean history, then merge everything by point ID. Subscribing first leaves no
gap between the two; the ID merge removes the overlap. The merge is a pure function over a
store kept sorted by `recorded_at`, then ID, so it can be tested without a browser.
- The marker is the newest unflagged point. If it becomes flagged, `/api/latest` is read again.
- A `flags_changed` for a point the dashboard doesn't hold triggers one re-fetch of the
  trail, since a newly clean point's position is not in the message.
- The trail breaks at 120 s, the server's default, because live points carry no
  `segment_start` and the setting isn't exposed. History always uses the server's value.
- On 4401, one HTTP request decides: 401 means sign in again, anything else means reconnect.
- The dashboard sends nothing after signing in, so an idle connection never holds the server
  awake by itself.

### D7. Waking and unreachable look the same to a browser
A sleeping, starting or failing server can show up as a hanging request, a 502/503, or a
network error with no detail (the host's own error page has no CORS headers). All of these mean
"not reachable yet": the dashboard polls the public `/health` every 5 s with a 60 s timeout and
shows the waiting time. Only a real 401 from the API counts as a bad token.

### D8. Track history is a snapshot
A chosen track is loaded once, page by page (10,000 points) through `next_cursor`, with the
time it was loaded and a reload button. Clean and raw are separate requests, because
`segment_start` differs between them. Live points do not change a loaded track. Section lookup
for a selected point uses `GET /api/locate?point_id=`.

### D9. Times
All times are kept in UTC. Picking and showing use the farm's time zone through the Temporal
API (with a polyfill), never the computer's zone. "Last seen" ages use the computer's clock,
corrected by the server's `Date` header when the browser exposes it, so the backend's CORS
settings expose that header.

### D10. Code and tools
Vite + React + TypeScript in strict mode, plain React state with small hooks, no state or
component library. npm with a committed `package-lock.json`; Node pinned in `.node-version`.
The backend address is a build setting, `VITE_API_BASE_URL`, which is public.

### D11. Tests
- Vitest for the pure parts: the point store, projection, time zones, paging, reconnect
  timing, plan choice. Testing Library for sign-in and the panels, against a fake server.
- Backend: pytest for CORS, in the existing suite.
- A manual check against production, which only reads: sign in, farm area, section
  "rectangle", and the phone moving live.
- CI gets a job "Dashboard: checks, tests and build". Making it a required check is a GitHub
  setting only the user can change.

## Risks / Trade-offs

- [The admin token can change data, and it is in the browser] → not remembered by default,
  strict Content-Security-Policy, no third-party scripts; a leaked token is replaced with
  `farmtwin-admin admin-token new`.
- [A dashboard left visible all day keeps reconnecting, so Render and Neon stay awake and use
  free allowance] → hidden tabs stop after 5 minutes; a visible one is taken as wanted.
- [A day of 1-per-second points is many megabytes of JSON, and free bandwidth is limited] →
  the default range is today only, loading shows progress and can be cancelled; the real size
  is measured in task 5.4, and reported if compression on the backend looks needed.
- [The trail's 120 s gap differs if the server's setting is changed] → affects only the live
  trail; history is exact.
- [OpenFreeMap has no guarantee] → shapes draw without it, and its address is one constant.
- [The name `farmtwin-dashboard` may be taken on onrender.com] → the allowed origin is set
  after the site exists, from its real address.

## Migration Plan

1. Merge the change; the backend redeploys with no origins allowed, so nothing changes yet.
2. The user creates the static site on Render (free) and notes its address.
3. The user sets `FARMTWIN_DASHBOARD_ORIGINS` to that address; the backend restarts.
4. Check sign-in, the farm and live movement.

Rollback: remove the setting or the static site. No data or database change is involved.
