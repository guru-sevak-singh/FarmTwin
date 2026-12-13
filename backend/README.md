# FarmTwin backend

FastAPI + PostgreSQL/PostGIS (Neon) service for FarmTwin's GPS tracking core.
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
| `GET /api/history/points` | admin token | Raw or clean track of a device or machine over ≤31 days |
| `GET /api/devices` | admin token | Devices with current machine and last-seen times |
| `GET /api/latest` | admin token | Latest clean point per device |
| `GET /api/machines` | admin token | Machines |
| `WS /api/live` | admin token (first message) | Live `points` and `flags_changed` events |

Tokens go in the header `Authorization: Bearer <token>`. For the WebSocket, send
`{"type": "auth", "token": "<admin token>"}` as the first message within 5 seconds.
All times are UTC (ISO-8601 with `Z`).

## Tests

Tests use the Neon `test` branch (`FARMTWIN_TEST_DATABASE_URL`). Each run creates its
own schema there and drops it afterwards. Quick run (about 3 minutes, skips the
30,000-point offline sync test):

```powershell
uv run pytest -m "not slow"
```

Everything (about 5 minutes):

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

Build command. This installs uv with its official installer (not pip) into the project
folder, so it is still there when the service starts:

```
curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$PWD/.bin" UV_NO_MODIFY_PATH=1 sh && ./.bin/uv sync --frozen --no-dev
```

Start command (runs the migrations, then the server with one worker, which the live
feed needs):

```
./.bin/uv run --frozen --no-dev alembic upgrade head && ./.bin/uv run --frozen --no-dev uvicorn farmtwin.api.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"
```

Environment variables (**Environment** tab):

| Variable | Value |
|---|---|
| `DATABASE_URL` | Neon `production` branch, direct (unpooled) connection string |
| `FARMTWIN_ENV` | `production` |
| `FARMTWIN_ADMIN_TOKEN_SHA256` | Hash printed by `farmtwin-admin admin-token new` |
| `UV_PYTHON_INSTALL_DIR` | `/opt/render/project/src/backend/.uv-python` |
| `UV_CACHE_DIR` | `/opt/render/project/src/backend/.uv-cache` |
| `UV_PYTHON_PREFERENCE` | `only-managed` |

The two `UV_*` variables keep uv's Python and cache inside the project folder, so the
Python 3.14 that uv downloads at build time is still there when the service starts.
Render provides HTTPS automatically. In production the server refuses to start unless
`DATABASE_URL` and `FARMTWIN_ADMIN_TOKEN_SHA256` are set.

The free instance sleeps after about 15 minutes without requests, and the first request
after that takes 30–60 seconds. The phone app retries, and uploads are idempotent, so
nothing is lost or duplicated.
