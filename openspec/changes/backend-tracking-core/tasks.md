# Tasks

## 1. Project scaffold and database

- [x] 1.1 Create the uv project in `backend/` (src layout, package `farmtwin`, Python 3.14) with dependencies added via `uv add` (FastAPI, Uvicorn, SQLAlchemy, GeoAlchemy2, psycopg, Alembic, pydantic-settings, Typer, pyproj) and dev dependencies (pytest, pytest-asyncio, httpx, hypothesis, ruff); verify `uv sync` succeeds and `uv run python -c "import farmtwin"` works
- [x] 1.2 Add settings loading (D12) with `.env.example` documenting `DATABASE_URL`, `FARMTWIN_ENV`, `FARMTWIN_ADMIN_TOKEN_SHA256` and `FARMTWIN_TEST_DATABASE_URL`; verify with a unit test that production mode without the admin token hash fails to start
- [x] 1.3 USER STEP: create a Neon project with a `main` and a `test` branch and put the direct (unpooled) connection strings in `backend/.env`; verify a connection with a small `uv run` check script
- [x] 1.4 Write the first Alembic migration (PostGIS extension; device, machine, assignment, gps_point with generated `geog`, point_quality, upload_conflict and settings tables; immutability trigger D4; indexes D3); verify that `uv run alembic upgrade head` and `downgrade base` both succeed on the test branch
- [x] 1.5 Set up the pytest fixture that creates a throwaway schema per session, migrates it and drops it afterwards (D13); verify with a test proving UPDATE and DELETE on `gps_point` raise errors

## 2. Access control and admin command line

- [x] 2.1 Implement token generation and hashing (D9) and the `farmtwin-admin` commands `device register|list|revoke|rotate` and `admin-token new`; verify tests show the token printed once, only the hash stored, and list output with no token
- [x] 2.2 Implement FastAPI auth dependencies for device and admin tokens, with 401 error codes `missing_token`/`invalid_token`, and the public `GET /health`; verify tests for every api-access scenario (wrong, missing, revoked, rotated, cross-type token, health)
- [x] 2.3 Document the admin commands in `backend/README.md`, with PowerShell examples run against Neon (D11); verify that every documented command runs as written

## 3. Machine registry

- [x] 3.1 Implement the `farmtwin-admin machine create|list` and `assign start|end|delete|list` commands, with overlap checks for both the device and the machine; verify tests for duplicate names, overlap errors naming the conflict, and delete with confirmation
- [x] 3.2 Implement attribution of points to machines at `recorded_at` (start inclusive, end exclusive) and `GET /api/machines`; verify the machine-registry scenarios, including late arrival and an unassigned device

## 4. GPS ingestion

- [x] 4.1 Implement per-point validation (D6) with rejection reasons (`lat_out_of_range`, `recorded_at_no_timezone`, etc.) and the 413 `batch_too_large` response; verify unit tests for each reason and for a mixed batch
- [x] 4.2 Implement `POST /api/device/points` with the insert-on-conflict logic, duplicate/conflict detection, conflict payload storage (D5), `received_at` and the full response contract; verify the gps-ingestion scenarios (twice-sent batch, same ID with different content, every point accounted for, raw values round-trip exactly)
- [x] 4.3 Add an offline-sync integration test: 30,000 generated points uploaded in shuffled, partly repeated batches; verify exactly 30,000 rows and history in recorded_at order

## 5. Quality engine

- [x] 5.1 Implement the pure quality engine (D7): accuracy, accuracy_unknown, future and jump flags with the spike rule and geodesic distances; verify unit tests for every gps-quality scenario (spike, 3-point excursion, relocation, parked jitter, exact threshold, machine speed limit)
- [x] 5.2 Add a Hypothesis property test showing that flags are identical for any arrival order and batch split; verify it passes with at least 200 examples
- [x] 5.3 Wire windowed recomputation into the upload transaction, and full recomputation into `settings set`, machine speed changes and assignment changes; verify integration tests (loosening the threshold clears flags, raw values unchanged) and `farmtwin-admin settings show`

## 6. History and overview endpoints

- [ ] 6.1 Implement `GET /api/history/points` (selector rules, half-open range, 31-day limit, clean filter, keyset cursor, `segment_start`, machine-window filtering); verify the track-history scenarios, including 25,000-point paging with no gaps or repeats
- [ ] 6.2 Implement `GET /api/devices` and `GET /api/latest`; verify tests for last-seen fields and one latest clean point per device

## 7. Live feed

- [ ] 7.1 Implement the `/api/live` WebSocket with first-message auth, a 5 s timeout, close code 4401 and 30 s pings; verify tests for valid, wrong and silent clients
- [ ] 7.2 Implement the after-commit broadcaster (D10) for `points` events (with `backfill`) and `flags_changed` events; verify tests for live upload within 2 s, no message on a retried batch, a spike resolved by the next point, and an old backlog marked backfill

## 8. Deployment and end-to-end check

- [ ] 8.1 Write `backend/README.md` sections on local run (`uv run uvicorn …`), tests (`uv run pytest`) and the Render setup (D14); verify that the local run and the test commands work as written on Windows
- [ ] 8.2 USER STEP: create the Render web service and set its environment variables; verify that `/health` returns 200 over HTTPS, and confirm uv build support (the design's open question)
- [ ] 8.3 End-to-end on production: register the Moto G45 and a tractor, assign them, upload sample points with curl or a PowerShell script, and watch them arrive on `/api/live`; verify a wrong token gets 401 and history returns the points in order

## Workflow follow-up

- After review and approval of the implementation, archive this change with `/openspec-archive-change`.
- Then propose change 2, `backend-farm-planning`.
