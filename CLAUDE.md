# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What FarmTwin is

A farm tracking system. **Phase 1:** an Android phone acts as the "tractor". It records GPS points and sends them to a backend. A 3D web dashboard shows live movement, track history, and a field boundary that the user records by walking the field with the phone.

Status: the backend tracking core is built and deployed (https://farmtwin.onrender.com); its specs are in `openspec/specs/`. Farm planning (`backend-farm-planning`) is built, deployed and archived; its specs are in `openspec/specs/` too. The Android app (`android/`) and the view-only web dashboard (`dashboard/`, change `dashboard-3d`) are built; their changes are still open until their last checks with the phone and the live site are done.

## Project rules (non-negotiable)

1. **Spec-driven.** Write no code without an approved OpenSpec change. Start with `/openspec-propose "<idea>"`, then wait for the user to approve the proposal, design and tasks. Implement it with `/openspec-apply-change`, and finish with `/openspec-archive-change`. Use `/openspec-explore` to think a problem through without writing code. Specs live in `openspec/specs/`; changes in progress live in `openspec/changes/`.
2. **Accuracy first.** Correct GPS points, timestamps, geometry and coordinate systems matter more than anything else. This is small-scale, so don't design for scalability (no queues, sharding, caching layers, etc.).
3. **Free and open-source only.** No Google Maps and no paid map or graphics APIs or SDKs. Use OSS alternatives, such as OpenStreetMap-based tiles or data, three.js, and PostGIS.
4. **Offline-first phone.** The phone stores every GPS point locally before any upload, and syncs when the server is reachable. Expect the server to be unreachable for long periods: the Render free tier sleeps when idle and has a slow cold start. Uploads must be idempotent, so a retry never duplicates or loses points.
5. **The user is on Windows.** Explain anything you install or change: what it is, why it's needed, and where it went. Give shell commands in PowerShell.
6. **Diagrams first.** `docs/diagrams/` holds Mermaid flow diagrams of the whole system, which the user uses to explain FarmTwin before any document. Every code change that alters behaviour updates the matching diagram in the same PR, and an OpenSpec change is not archived until its diagrams match what was built (remove the **PLANNED** banner then). A new OpenSpec change gets its diagrams, marked **PLANNED**, when its proposal is written. Mermaid must render on GitHub: check it in the PR.

## Stack

| Part | Tech | Folder |
|---|---|---|
| Phone app | Kotlin + Jetpack Compose. Test device: Moto G45, Android 15 | `android/` |
| Backend | Python + FastAPI, managed with **uv** | `backend/` |
| Database | PostgreSQL + PostGIS, hosted on Neon | (accessed from `backend/`) |
| Backend hosting | Render free tier | |
| Dashboard | React + three.js | `dashboard/` |
| Firmware | ESP32 (not part of Phase 1) | `firmware/` |
| Specs | OpenSpec | `openspec/` |
| Diagrams | Mermaid in Markdown | `docs/diagrams/` |

## Tooling

- **Python: always use uv, never pip** (no `pip install` and no `python -m pip`). Use `uv add <pkg>`, `uv run <cmd>` and `uv sync`, and install interpreters with `uv python install`. `backend/.python-version` pins Python 3.14. Commit `uv.lock`.
- `python` is not on PATH on this machine; the Windows Store alias stands in for it. Run Python only through `uv run`.
- Node.js and npm are installed for the dashboard and for the OpenSpec CLI.
- OpenSpec CLI: `openspec` (npm package `@fission-ai/openspec`, installed globally). `openspec list` shows active changes, and `openspec validate <change>` checks one. After upgrading the CLI, run `openspec update` to refresh the skills in `.claude/skills/`.
- Project context for OpenSpec artifacts is in `openspec/config.yaml`. Keep it in sync with the rules above.

## Backend commands (run in `backend/`)

- Run locally: `uv run uvicorn farmtwin.api.main:app --reload`
- Tests: `uv run pytest -m "not slow"` (about 12 min against Neon). `uv run pytest` runs everything, including the slow tests: the 30,000-point offline sync test and the section-geometry property tests (about 25 min in total). One file: `uv run pytest tests/test_history_api.py`.
- Lint and format: `uv run ruff check .` and `uv run ruff format .`
- Migrations: `uv run alembic upgrade head`. This targets `DATABASE_URL`, which is the production Neon branch.
- Admin tool: `uv run farmtwin-admin --help` (devices, machines, assignments, settings, admin token).
- Production check: `uv run python scripts/e2e_production.py` (asks for the admin token).

Tests run against the Neon `test` branch (`FARMTWIN_TEST_DATABASE_URL` in `backend/.env`). Each run uses its own throwaway schema. `backend/.env` holds real connection strings: never print or commit it.

Deployment: Render reads `render.yaml` and builds only `backend/`. Every push to `main` that touches `backend/` redeploys. Render provides uv and Python itself.

## Android commands (PowerShell, run in `android/`)

The phone app is being built by `android-tracking-app` (setup, GPS recording, point sync). Setup steps are in `android/README.md`. Gradle needs `$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"`.

- Build: `.\gradlew.bat assembleDebug`. The APK goes to `android\app\build\outputs\apk\debug\app-debug.apk`.
- Unit tests (Robolectric and MockWebServer, about 1 min): `.\gradlew.bat testDebugUnitTest`
- Lint: `.\gradlew.bat lintDebug`
- Install on the phone over USB: `& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install -r app\build\outputs\apk\debug\app-debug.apk`

## Dashboard commands (PowerShell, run in `dashboard/`)

The web dashboard is being built by `dashboard-3d`. Details, settings and the Render steps are in `dashboard/README.md`.

- Install the packages: `npm ci`
- Run locally: `npm run dev`, then open http://localhost:5173. The backend it talks to must list that address in `FARMTWIN_DASHBOARD_ORIGINS`.
- Tests (a few seconds): `npm test`
- Lint: `npm run lint`
- Type check and build: `npm run build`

It is view only: its API client can send only GET. Its address for the backend, `VITE_API_BASE_URL`, is public, so never put a token in a `VITE_` setting.

## Git workflow (branch → PR → merge)

`main` is protected by a GitHub ruleset: nothing is pushed to it directly, and a pull request can merge only when CI is green.

1. Start from an up-to-date `main`: `git switch main` then `git pull`.
2. Create one branch per piece of work: `git switch -c <type>/<short-name>`, where type is `feat`, `fix`, `docs` or `chore` (for example `feat/backend-farm-planning`). One OpenSpec change usually gets one branch.
3. Commit in small steps, then `git push -u origin <branch>`.
4. Open a pull request into `main` on GitHub and fill in the template (`.github/pull_request_template.md`).
5. CI (`.github/workflows/ci.yml`) runs these checks (the first two are required): **Backend: lint and tests** (ruff, pytest without the slow tests, then the section-geometry property tests, all against a throwaway PostGIS container, in about a minute), **OpenSpec: validate** (`openspec validate --all --strict`), **Android: build and unit tests**, and **Dashboard: checks, tests and build**.
6. The user is the only reviewer, so no approval is required: when CI is green, **squash and merge**. GitHub deletes the branch afterwards. Merging a `backend/` change into `main` redeploys Render.
7. Back locally: `git switch main`, `git pull`, and delete the local branch with `git branch -d <branch>`.

Push and merge only when the user asks. Never force-push or push to `main`.
