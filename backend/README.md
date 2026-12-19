# FarmTwin backend

FastAPI + PostgreSQL/PostGIS (Neon) service for FarmTwin's GPS tracking core and farm
planning (farm boundary, season plans, sections and their status).
Everything Python-related is managed with **uv**; never use pip.

All commands below are PowerShell and are run from the `backend` folder:

```powershell
cd D:\projects\FarmTwin\backend
```

## Configuration

Settings come from environment variables or `backend\.env` (gitignored). See
[.env.example](.env.example) for every variable. To put a Neon connection string into
`.env` without pasting it anywhere visible, copy it in Neon's **Connect to branch**
dialog (connection pooling **off**), then run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\set-env-from-clipboard.ps1 DATABASE_URL
```

Use `FARMTWIN_TEST_DATABASE_URL` instead of `DATABASE_URL` for the `test` branch.

## Admin commands (`farmtwin-admin`)

The admin tool runs on your PC and talks directly to the database in `DATABASE_URL`.
There is no admin web page, and Render's free tier has no shell, so this is the
only way to manage devices. To run against a different settings file, put
`--env-file` before the command, for example
`uv run farmtwin-admin --env-file .env.production device list`.

### Admin token (for the dashboard)

```powershell
uv run farmtwin-admin admin-token new
```

Prints a new admin token and its SHA-256 hash:

- Keep the **token** private, for example in a password manager. The dashboard asks for it.
- Put the **hash** line `FARMTWIN_ADMIN_TOKEN_SHA256=...` into `backend\.env`, and into
  Render's environment settings in production, then restart the server.

Only the hash is stored anywhere. Running the command again replaces the token
once you update the hash.

### Devices

Register a phone. The device token is printed **once** and must then be entered in the
phone app:

```powershell
uv run farmtwin-admin device register "Moto G45"
```

List devices (tokens are never shown):

```powershell
uv run farmtwin-admin device list
```

Give a device a new token (for example if the phone was lost). The old token stops
working immediately:

```powershell
uv run farmtwin-admin device rotate "Moto G45"
```

Revoke a device for good. Its token stops working immediately; its recorded GPS points
are kept. A revoked device cannot be reactivated, so register a new one instead. Add `--yes`
to skip the confirmation question:

```powershell
uv run farmtwin-admin device revoke "Moto G45"
```

Devices can be referred to by name or by ID.

### Settings

Show every setting (quality checks, history and farm planning):

```powershell
uv run farmtwin-admin settings show
```

Farm-planning settings:

| Option | Default | What it does |
|---|---|---|
| `--section-tolerance-m` | 0.5 | Widest strip (m) by which a section may overlap a neighbour or stick out of the farm |
| `--walk-speed-limit-kmh` | 15 | Speed limit for points recorded during a boundary walk; faster jumps are flagged and left out of the shape |
| `--bigha-m2` | not set | Size of one bigha in m² (it differs by region); areas show bigha only once this is set |
| `--unset-bigha` | | Stop showing bigha |

For example:

```powershell
uv run farmtwin-admin settings set --bigha-m2 2529.29
uv run farmtwin-admin settings set --section-tolerance-m 1.0
```

Changing the walk speed limit recomputes the quality flags of walk points. Changing the
tolerance affects only sections added or re-walked afterwards; stored boundaries are
never changed.

## Database migrations

Create or upgrade the tables in the database named by `DATABASE_URL`:

```powershell
uv run alembic upgrade head
```

On Render this runs automatically at every start (see below). Migrations only add
things; raw GPS points are protected by a database trigger and can never be updated or
deleted.

## Running the server locally

```powershell
uv run uvicorn farmtwin.api.main:app --reload
```

Then open <http://127.0.0.1:8000/health> (should show `{"status":"ok",...}`) or
<http://127.0.0.1:8000/docs> for the interactive API documentation. The dashboard
endpoints need the admin token (see above); without `FARMTWIN_ADMIN_TOKEN_SHA256`
set, they answer 401.

> Note: locally, `DATABASE_URL` points at the same Neon branch production uses. That
> is fine at this scale, but data you upload while testing is real (and permanent).
> For throwaway experiments, point `DATABASE_URL` at another Neon branch.

### API summary

| Method and path | Auth | Purpose |
|---|---|---|
| `GET /health` | none | Liveness check (no database access) |
| `POST /api/device/points` | device token | Upload 1–500 GPS points, idempotent by point `id` |
| `GET /api/device/me` | device token | Check the token: the device's ID, name and the server's UTC time; stores nothing |
| `GET /api/history/points` | admin token | Raw or clean track of a device or machine over ≤31 days |
| `GET /api/devices` | admin token | Devices with current machine and last-seen times |
| `GET /api/latest` | admin token | Latest clean point per device |
| `GET /api/machines` | admin token | Machines |
| `WS /api/live` | admin token (first message) | Live `points` and `flags_changed` events |
| `POST /api/device/walks/{walk_id}/finish` | device token | Finish a boundary walk: polygon from its clean points |
| `GET /api/units` | admin token | Area units and their sizes in m² |
| `PUT`, `GET /api/farm` | admin token | Create or rename the farm; read it with its current boundary |
| `POST`, `GET /api/farm/boundaries` | admin token | Add a boundary version from a finished walk; list every version |
| `POST`, `GET /api/plans` | admin token | Create a season plan; list plans (`agricultural_year`, `include_archived`) |
| `GET`, `PATCH /api/plans/{id}` | admin token | A plan with its sections; change fields or archive it |
| `POST /api/plans/{id}/copy` | admin token | New plan with the source's sections (no statuses) |
| `POST /api/plans/{id}/sections` | admin token | Add a section from a finished walk |
| `GET`, `PATCH /api/sections/{id}` | admin token | Read a section; change name, crop or purpose |
| `PUT /api/sections/{id}/boundary` | admin token | Re-walk a section (the old boundary is kept) |
| `GET /api/sections/{id}/boundaries` | admin token | A section's boundary history |
| `POST /api/sections/{id}/remove` | admin token | Remove a section (kept and readable) |
| `POST`, `GET /api/sections/{id}/events` | admin token | Append a status or retract event; the full history |
| `GET /api/locate` | admin token | Which section(s) a point was in (`point_id`, or `lat`, `lon`, `at`) |

Tokens go in the header `Authorization: Bearer <token>`. For the WebSocket, send
`{"type": "auth", "token": "<admin token>"}` as the first message within 5 seconds.
All times are UTC (ISO-8601 with `Z`).

## Farm planning

**Two tokens on the phone.** The phone uploads GPS points and finishes boundary walks
with its **device token**. Planning (farm, plans, sections, status events) is admin-only,
so the phone also needs the **admin token**, entered once on its admin sign-in screen.
The dashboard uses the admin token too. If a phone with the admin token is lost, make a
new admin token with `farmtwin-admin admin-token new` and enter it again on the other
clients.

**Every write is idempotent.** Each create carries an `id` made by the client (a UUID).
Sending the same request again returns the stored result (status 200 instead of 201);
the same `id` with different content returns 409 `id_conflict`. So the phone can queue
planning edits offline and retry them, just like GPS points.

**Walking a boundary for an accurate area:**

1. Start the walk on the phone; it tags every point with the walk's ID.
2. Walk along the **centre of the bund** (the raised edge), at a steady walking pace,
   all the way round, and finish where you started. Don't cross your own path: a walk
   that crosses itself is refused (`walk_self_intersecting`, with where it crosses).
3. Finish the walk on the phone. If not all points have synced yet, the server answers
   409 `walk_incomplete`; the phone keeps syncing and tries again.

The server builds the polygon only from clean points: GPS spikes (faster than the walk
speed limit) and inaccurate points are left out, and points within 0.5 m of the
previous one (standing still) are dropped. Areas are computed on the WGS84 ellipsoid.

**The 0.5 m section tolerance.** A section must lie inside the farm boundary and must
not overlap other sections of the same plan, except for strips no wider than the
section tolerance (0.5 m by default). Boundaries are always stored exactly as walked.
Phone GPS is usually off by 3–5 m, so two neighbours walked along the same bund often
end up 1–5 m apart, and the second one is then refused with `section_overlap` (naming
the neighbour and the overlap area). Walk shared bunds carefully, or raise the
tolerance with `farmtwin-admin settings set --section-tolerance-m`.

## Tests

Tests use the Neon `test` branch (`FARMTWIN_TEST_DATABASE_URL`). Each run creates its
own schema there and drops it afterwards. Every query crosses the network to Neon,
so runs are slow locally. Quick run (about 12 minutes, skips the slow tests):

```powershell
uv run pytest -m "not slow"
```

Everything, about 25 minutes. The slow tests are the 30,000-point offline sync test
(about 2 minutes) and the section-geometry property tests, which make thousands of
small queries (about 11 minutes). CI runs all of them against its own local database
in about a minute:

```powershell
uv run pytest
```

Lint and format check:

```powershell
uv run ruff check .
uv run ruff format --check .
```

## Deploying to Render (free tier)

The easiest way: in the Render dashboard choose **New → Blueprint**, pick the GitHub
repository, and Render reads `render.yaml` at the repository root. It asks only for the
two secret values (`DATABASE_URL`, `FARMTWIN_ADMIN_TOKEN_SHA256`). Render connects the
whole repository but builds and runs only `backend/`; changes elsewhere don't redeploy.

The same settings, if you create the service by hand (**New → Web Service**):

| Setting | Value |
|---|---|
| Root directory | `backend` |
| Runtime / language | Python |
| Instance type | Free |
| Build command | see below |
| Start command | see below |
| Health check path | `/health` |

Build command (Render installs uv, and the Python version from `.python-version`, by
itself):

```
uv sync --frozen --no-dev
```

Start command (runs the migrations, then the server with one worker, which the live
feed needs):

```
uv run --frozen --no-dev alembic upgrade head && uv run --frozen --no-dev uvicorn farmtwin.api.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"
```

Environment variables (**Environment** tab):

| Variable | Value |
|---|---|
| `DATABASE_URL` | Neon `production` branch, direct (unpooled) connection string |
| `FARMTWIN_ENV` | `production` |
| `FARMTWIN_ADMIN_TOKEN_SHA256` | Hash printed by `farmtwin-admin admin-token new` |
| `FARMTWIN_DASHBOARD_ORIGINS` | Address of the web dashboard, e.g. `https://farmtwin-dashboard.onrender.com` (exact, no final slash; several separated by commas). Without it, browsers block the dashboard from reading the API. The admin token is still needed. |

Render provides HTTPS automatically. In production the server refuses to start unless
`DATABASE_URL` and `FARMTWIN_ADMIN_TOKEN_SHA256` are set.

The free instance sleeps after about 15 minutes without requests, and the first request
after that takes 30–60 seconds. The phone app retries, and uploads are idempotent, so
nothing is lost or duplicated.
