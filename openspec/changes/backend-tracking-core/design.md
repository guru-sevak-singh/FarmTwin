# Design

## Context

`backend/` is empty apart from `.python-version`, which pins 3.14. The rules this design must follow are in the specs under `specs/`, and the motivation is in proposal.md. These constraints shape the approach:

- **Small scale:** one farm, a few devices, a few machines.
- **Hosting:** a single Render free-tier instance that sleeps when idle and offers no shell access.
- **Database:** Neon Postgres on the free tier, which has a small storage quota and a connection pooler.
- **Data:** raw GPS data is never altered or deleted, and quality flags must not depend on the order points arrive in.
- **Tooling:** uv only (never pip), and Windows for development.

## Goals / Non-Goals

**Goals:**
- Make raw-data immutability and point-ID idempotency guarantees enforced by the database, not just by convention.
- Make quality flags a deterministic function of (sorted raw points, settings, assignments), so they can always be recomputed.
- Keep one process with one dependency path: no Redis, no queue, no background worker.

**Non-Goals:**
- Horizontal scaling or more than one Uvicorn worker.
- Track smoothing or map matching. The clean track simply leaves out flagged points.
- Farm geometry, sections and areas (change 2), and serving the dashboard (change 4).

## Decisions

Each decision gives a one-line reason, then the alternatives considered.

### D1. Project layout: one uv project, `backend/src/farmtwin/`
It contains the FastAPI app (`api/`), domain logic (`quality/`, `ingest/`), database models, Alembic migrations, and a Typer admin command-line tool that uv exposes as the `farmtwin-admin` command.
- **Reason:** one package and one lockfile is the simplest set-up that keeps the app and the admin tool on the same models.
- **Alternatives:** separate admin and API packages. Rejected because they would duplicate models.

### D2. Database access: SQLAlchemy 2 Core (synchronous) + psycopg 3, with Alembic migrations
Use Neon's **direct (unpooled)** connection string, with a small app-side pool of about 5 connections. HTTP endpoints are plain `def` functions, which FastAPI runs in its thread pool; only the live-feed WebSocket is async.
- **Reason:** psycopg 3 is well supported with PostGIS types. The direct endpoint avoids prepared-statement problems with PgBouncer transaction pooling, and a handful of connections is plenty at this scale. Synchronous access was chosen during implementation: psycopg's async mode refuses Windows' default event loop (verified), and sync code runs the same on Windows and on Render with no loop workarounds.
- **Alternatives:**
  - Async SQLAlchemy with psycopg: needs a Windows-only event-loop override in the app and the tests.
  - asyncpg: needs statement-cache workarounds behind Neon's pooler and rejects Neon's `channel_binding` URL option.
  - Raw SQL only: more boilerplate for little gain.

### D3. Raw point storage keeps the original numbers exactly
`gps_point` has:
- `id uuid PK`, `device_id`, `recorded_at timestamptz`, `received_at timestamptz default now()`
- `lat`/`lon` as `double precision` plus the optional raw fields
- `raw jsonb`: the point exactly as received
- `geog geography(Point,4326)`, generated and stored from lon/lat

There are indexes on `(device_id, recorded_at, id)` and a GiST index on `geog`.
- **Reason:** keeping the doubles and the original JSON guarantees exact round-trips and an audit trail. The generated geography column gives PostGIS queries for free (change 2 needs them).
- **Alternatives:** storing only the geometry, which risks loss of precision on round-trip.

### D4. Immutability is enforced in the database
A trigger on `gps_point` raises an error on every `UPDATE` and `DELETE`. Flags live in a separate table, `point_quality(point_id PK → gps_point, flags text[], computed_at)`.
- **Reason:** this way no bug, script or future change can silently alter raw data.
- **Alternatives:** a flags column on `gps_point`, which would need UPDATEs and so weaken the guarantee.

### D5. Idempotent upload with `INSERT … ON CONFLICT (id) DO NOTHING RETURNING id`
IDs that are not returned are compared with the stored rows: if the values match, they are duplicates; if not, they are conflicts. A conflicting payload is saved in full in `upload_conflict(id, point_id, device_id, payload jsonb, received_at)`.
- **Reason:** a single statement is atomic and race-free. Storing the conflicting payload keeps the promise that no data is ever thrown away.
- **Alternatives:** checking first and then inserting, which can race between two concurrent retries.

### D6. Batch parsing validates each point separately
The request body is parsed as `{"points": list[dict]}`, and each dict is validated by a Pydantic model one at a time.
- **Reason:** FastAPI's default whole-body validation would reject the entire batch for one bad point, and the spec requires per-point rejection.

### D7. Quality engine: a deterministic, windowed recomputation in Python
For one device, it sorts points by `(recorded_at, id)`.
- **Accuracy and future flags:** computed per point.
- **Jump candidates:** only points without accuracy or future flags.
- **Implied speed:** `max(0, d − accᵢ − accⱼ) / Δt`, where `d` is the geodesic distance (pyproj `Geod` on WGS84, Karney's method). If `Δt = 0` and the adjusted `d > 0`, the speed counts as infinite. A missing accuracy counts as 0 in this formula; such points are already excluded as `accuracy_unknown`.
- **Spike rule:** when the step into point `i` exceeds the limit, look for the smallest `j ≤ i+N−1` where the step out of `j` also exceeds the limit, and the "bridge" from `i−1` straight to `j+1` does not. If one is found, flag `i..j`. Otherwise flag nothing, because the movement is a genuine relocation.
- **Speed limit:** that of the machine assigned at the later point of each pair, else the default.

**On upload:** recompute the window from `N+1` candidate points before the earliest new point to `N+1` after the latest one, in the same transaction as the insert, and send `flags_changed` for any differences.

**When settings, a machine's max speed or an assignment change:** recompute everything affected (at this scale, that's seconds).
- **Reason:** the result depends only on the sorted sequence. The window covers every point whose flag could depend on the new ones, so the flags are independent of arrival order, as the spec requires. Karney's geodesic method is accurate to nanometres, so the distances add no error of their own.
- **Alternatives:**
  - Doing it in SQL with window functions: hard to express the "return" rule.
  - Haversine: up to 0.5% error, which is avoidable.
  - Asynchronous recomputation: no worker on the free tier, and it adds a period where flags are inconsistent.

### D8. Settings live in a single-row `settings` table
It holds the accuracy threshold, default speed limit, N, future tolerance, segment gap and backfill threshold. They are changed only with `farmtwin-admin settings set …`, which then triggers recomputation.
- **Reason:** values in the database apply to both the app and the admin tool without a redeploy.

### D9. Tokens: random 256-bit values, hashed with SHA-256, looked up by hash
- **Format:** `ftd_<base64url>` for devices and `fta_<base64url>` for the admin token.
- **Device tokens:** the hash is stored in the `device` table with a unique index.
- **Admin token:** only its hash is put in the `FARMTWIN_ADMIN_TOKEN_SHA256` environment variable. The `farmtwin-admin admin-token new` command prints the token and its hash.
- **Comparison:** `hmac.compare_digest`.
- **Reason:** for high-entropy random tokens a plain SHA-256 cannot be brute-forced, and unlike argon2 it allows an indexed lookup. Argon2 is meant for human passwords. The prefix makes it impossible to use the wrong kind of token by mistake.
- **Alternatives:** JWTs, which would add expiry and signing complexity with no benefit for a fixed set of devices.

### D10. Live feed: an in-process broadcaster, used after commit
A set of authenticated WebSocket connections, held in memory, receives messages after the upload transaction commits. The synchronous upload handler hands messages to the event loop thread with `anyio.from_thread`.
- **Reason:** there's a single instance, so no pub/sub is needed, and broadcasting after commit means clients never see points that were rolled back.
- **Constraint:** Uvicorn must run with one worker.

### D11. The admin tool runs from your PC against Neon
`uv run farmtwin-admin --env-file .env.production …`
- **Reason:** Render's free tier has no shell. The admin tool only needs the database connection string, and keeping it local means it isn't exposed over HTTP.

### D12. Configuration through environment variables with pydantic-settings
The variables are `DATABASE_URL`, `FARMTWIN_ENV` (`dev`/`test`/`production`) and `FARMTWIN_ADMIN_TOKEN_SHA256`. In production, startup fails if any are missing.
- **Reason:** this is the standard pattern on Render, and `.env` files are already gitignored.

### D13. Tests use pytest against a real PostGIS database: a dedicated Neon `test` branch
Each test session creates a uniquely named schema, runs the migrations into it and drops it at the end. `FARMTWIN_TEST_DATABASE_URL` points at the branch.
- **Reason:** geography, trigger and `ON CONFLICT` behaviour must be tested on real PostGIS. A Neon branch needs nothing installed on Windows.
- **Alternative:** Docker Desktop with the `postgis/postgis` image. It runs offline and faster, and can be swapped in by changing the URL.
- **Pure unit tests:** the quality engine is tested without a database, using property-based tests (shuffled arrival order gives the same flags).

### D14. Deploying to Render
- **Build:** `uv sync --frozen`, using Render's native uv support if it detects `uv.lock`; otherwise uv is installed with its official standalone installer in the build command, never pip.
- **Start:** `uv run alembic upgrade head && uv run uvicorn farmtwin.api.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers`.
- **Health check:** `/health`, which doesn't query the database, so cold starts stay quick.
- **HTTPS:** provided by Render.
- **Reason:** migrations run automatically on deploy, and there is a single worker for the live feed (D10).

## Risks / Trade-offs

- **[Neon free storage quota, roughly 0.5 GB; please verify the current limit]** → About 300 bytes per point including indexes. At a 5 s interval, 8 h/day and one device, that's about 1.7 MB/day, so several years of use. The admin tool reports database size.
- **[Render cold start of 30–60 s; the phone's first upload may time out]** → The phone retries with backoff (change 3). Idempotency (D5) makes retries safe.
- **[Recomputing flags inside the upload transaction makes uploads slower]** → The window is bounded at about 2(N+1) points plus the batch, which takes milliseconds at a 500-point batch.
- **[A spike longer than N points is not flagged]** → N is configurable. The raw data is kept, so flags can be recomputed later with a bigger N.
- **[A spike at the very end of the current data can't be confirmed yet]** → Its flags are corrected when the next points arrive. The `flags_changed` event tells the dashboard.
- **[The broadcaster is lost on restart, and messages are missed while sleeping]** → The spec says clients catch up through history and latest-position queries.
- **[SHA-256 token hashes would be weak for guessable tokens]** → Tokens are always generated by the server with 256 bits of randomness and are never chosen by people.
- **[The trigger blocks even legitimate maintenance]** → That's deliberate. A migration has to disable the trigger explicitly and visibly.

## Migration Plan

This is a greenfield project with no existing data.
1. Create the Neon project and its `test` branch, and enable PostGIS (the first Alembic migration runs `CREATE EXTENSION IF NOT EXISTS postgis`).
2. Create the Render web service from the repo, using `backend/` as its root, and set the environment variables.
3. Generate the admin token, register the Moto G45 device, and create the machines and assignment with the local admin tool.

**Rollback:** redeploy the previous commit. Migrations in this change only add things.

## Open Questions

- ~~Render may support uv natively~~ **Resolved (deploy, 2026-12-13):** Render installs uv and the Python version from `backend/.python-version` (3.14.11) itself; the build command is just `uv sync --frozen --no-dev`. Render's uv rejects `UV_PYTHON_PREFERENCE`, so don't set it.
