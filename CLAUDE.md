# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What FarmTwin is

A farm tracking system. **Phase 1:** an Android phone acts as the "tractor". It records GPS points and sends them to a backend. A 3D web dashboard shows live movement, track history, and a field boundary that the user records by walking the field with the phone.

Status: the backend tracking core is built and deployed (https://farmtwin.onrender.com); its specs are in `openspec/specs/`. Farm planning (`backend-farm-planning`) is drafted and awaiting review. The Android app and dashboard don't exist yet.

## Project rules (non-negotiable)

1. **Spec-driven.** Write no code without an approved OpenSpec change. Start with `/openspec-propose "<idea>"`, then wait for the user to approve the proposal, design and tasks. Implement it with `/openspec-apply-change`, and finish with `/openspec-archive-change`. Use `/openspec-explore` to think a problem through without writing code. Specs live in `openspec/specs/`; changes in progress live in `openspec/changes/`.
2. **Accuracy first.** Correct GPS points, timestamps, geometry and coordinate systems matter more than anything else. This is small-scale, so don't design for scalability (no queues, sharding, caching layers, etc.).
3. **Free and open-source only.** No Google Maps and no paid map or graphics APIs or SDKs. Use OSS alternatives, such as OpenStreetMap-based tiles or data, three.js, and PostGIS.
4. **Offline-first phone.** The phone stores every GPS point locally before any upload, and syncs when the server is reachable. Expect the server to be unreachable for long periods: the Render free tier sleeps when idle and has a slow cold start. Uploads must be idempotent, so a retry never duplicates or loses points.
5. **The user is on Windows.** Explain anything you install or change: what it is, why it's needed, and where it went. Give shell commands in PowerShell.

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

## Tooling

- **Python: always use uv, never pip** (no `pip install` and no `python -m pip`). Use `uv add <pkg>`, `uv run <cmd>` and `uv sync`, and install interpreters with `uv python install`. `backend/.python-version` pins Python 3.14. Commit `uv.lock`.
- `python` is not on PATH on this machine; the Windows Store alias stands in for it. Run Python only through `uv run`.
- Node.js and npm are installed for the dashboard and for the OpenSpec CLI.
- OpenSpec CLI: `openspec` (npm package `@fission-ai/openspec`, installed globally). `openspec list` shows active changes, and `openspec validate <change>` checks one. After upgrading the CLI, run `openspec update` to refresh the skills in `.claude/skills/`.
- Project context for OpenSpec artifacts is in `openspec/config.yaml`. Keep it in sync with the rules above.

## Backend commands (run in `backend/`)

- Run locally: `uv run uvicorn farmtwin.api.main:app --reload`
- Tests: `uv run pytest -m "not slow"` (about 3 min). `uv run pytest` runs everything, including the 30,000-point offline sync test (about 5 min). One file: `uv run pytest tests/test_history_api.py`.
- Lint and format: `uv run ruff check .` and `uv run ruff format .`
- Migrations: `uv run alembic upgrade head`. This targets `DATABASE_URL`, which is the production Neon branch.
- Admin tool: `uv run farmtwin-admin --help` (devices, machines, assignments, settings, admin token).
- Production check: `uv run python scripts/e2e_production.py` (asks for the admin token).

Tests run against the Neon `test` branch (`FARMTWIN_TEST_DATABASE_URL` in `backend/.env`). Each run uses its own throwaway schema. `backend/.env` holds real connection strings: never print or commit it.

Deployment: Render reads `render.yaml` and builds only `backend/`. Every push to `main` that touches `backend/` redeploys. Render provides uv and Python itself.

Android and dashboard commands don't exist yet. Add them here once their OpenSpec changes create them.
