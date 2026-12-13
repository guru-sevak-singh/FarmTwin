# Proposal

## Why

FarmTwin Phase 1 needs a trustworthy record of where each machine went and when. The phone app and the 3D dashboard both depend on it, so the backend's tracking core comes first. Accuracy and offline sync are the hardest parts to get right, and they must be correct before anything is built on top of them.

This is change 1 of 4 in the approved Phase 1 build order:

1. **`backend-tracking-core`** (this change): devices, machines, GPS ingestion, quality flags, history and the live feed.
2. `backend-farm-planning`: farm boundary, season plans, sections, status events, areas and units, point-in-section lookup.
3. `android-tracking-app`: offline store, foreground tracking, batched sync, boundary walk, planning forms.
4. `dashboard-3d`: scene built from the farm boundary, sections, live marker and history playback, served by the backend.

## What Changes

- A new FastAPI backend in `backend/`, managed with uv, backed by PostgreSQL + PostGIS (Neon).
- Admin command-line tool to register devices (the secret token is shown once and stored hashed), create machines, record device-to-machine assignments with time ranges, and set quality thresholds.
- Device-token authentication on every device request, and a single shared admin token for the dashboard and admin API (there are no user accounts in Phase 1).
- An idempotent batch upload endpoint for GPS points keyed by client UUID. Raw values are stored exactly as received, with server `received_at`.
- Quality flags (`low_accuracy`, `impossible_jump`, `future_timestamp`) that are derived from raw data and recomputed when thresholds change or late points arrive. Raw points are never deleted or edited.
- History queries: raw track and clean track for a device or machine over a time range, always ordered by `recorded_at`.
- A WebSocket feed that pushes newly stored points to the dashboard.
- The API contract for all of the above (the farm-planning endpoints come in change 2).

## Capabilities

### New Capabilities

- `api-access`: device registration and token authentication, plus the shared admin token that protects the admin and dashboard API.
- `machine-registry`: machines and the time-ranged history of which device was attached to which machine.
- `gps-ingestion`: idempotent batch upload of raw GPS points from devices, including storage guarantees and ordering rules.
- `gps-quality`: configurable quality checks that flag points without altering them, and the definition of a clean track.
- `track-history`: queries for raw and clean tracks by device or machine over a time range.
- `live-feed`: real-time push of newly accepted points to connected dashboard clients.

### Modified Capabilities

None (there are no existing specs).

## Impact

- **New code:** `backend/` (FastAPI app, database migrations, admin command-line tool, tests).
- **New dependencies (all open source):** FastAPI, Uvicorn, SQLAlchemy 2 + GeoAlchemy2, Alembic, asyncpg/psycopg, Typer (command-line tool), argon2-cffi or hashlib (token hashing), pytest, plus PostGIS on the database side.
- **Infrastructure:** a Neon project with the PostGIS extension enabled; a Render free-tier web service with HTTPS provided by Render.
- **Changes 3 and 4** build against the API contract defined here.
