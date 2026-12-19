# Proposal

## Why

The first real boundary walk (19 Dec 2026, 407 points, about 4 m accuracy, about 13,100 m²) was refused with `walk_self_intersecting`. The only crossing was 0.7 m from the start: the walker's last steps went slightly past their first steps, so the closing piece of the path crossed the opening piece. Almost everyone overshoots the start a little when they close a loop, so today nearly every real walk would be refused for a crossing that isn't really there.

## What Changes

- When the server finishes a walk, it looks for a **closing overlap**: the path crosses itself only where its first few metres meet its last few metres (at most 10 m of path at each end). The server cuts the ring at that crossing, drops the small overshoot at both ends, and builds the polygon from the rest.
- The trim is **not silent**. The finish result gains a `closing_overlap` field: how many points were left out and how many metres of path were cut at the start and at the end. It is `null` when nothing was trimmed.
- Any other crossing is still refused with 422 `walk_self_intersecting` and its location, as today. A walk whose ring still crosses itself after the trim is refused too.
- The raw walk points are kept unchanged, as today. Only the polygon leaves out the overshoot.
- Diagram `docs/diagrams/04-farm-planning.md` (4.2, building the walk polygon) gets the new step, marked **PLANNED** until it is built.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `boundary-walk`: "Self-crossing walks rejected" now allows one exception, a small overlap where the walk closes, which is trimmed instead of refused. "Finish result" gains the `closing_overlap` field.

## Impact

- Backend: `backend/src/farmtwin/services/walks.py` (finishing a walk), `backend/tests/test_walks.py`, and one Alembic migration that adds a nullable `closing_overlap` column to `walk`, so a retried finish returns the same result.
- API: `POST /api/device/walks/{walk_id}/finish` gains one response field. Clients that ignore unknown fields, including the phone app, keep working without a change.
- Walks refused before this change stay refused. A refused walk is stored only on the phone, so it has to be walked again.
- Merging this into `main` redeploys the backend on Render.
