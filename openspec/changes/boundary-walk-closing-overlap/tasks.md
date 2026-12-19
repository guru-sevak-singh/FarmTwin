## 1. Backend

- [x] 1.1 Alembic migration: add `walk.closing_overlap jsonb NULL` (design D3)
- [x] 1.2 In `walks.py`: find head and tail crossings within `CLOSING_WINDOW_M = 10` m of path, build the trimmed candidates in order of least path cut, and keep the first one PostGIS accepts. If none, refuse as today (design D1, D2)
- [x] 1.3 Store `closing_overlap` with the walk and return it in the finish result, including on a retried finish (design D3)
- [x] 1.4 Tests in `test_walks.py`: overshoot at the start accepted (area within ±1%, `closing_overlap` filled), crossing 30 m from the start refused, overlap plus a middle crossing refused, figure-eight still refused, no crossing gives `closing_overlap` null, retried finish identical, raw points kept
- [x] 1.5 Replay the real refused walk of 19 Dec 2026 (407 points, on the Neon test branch) and check that it is accepted, with an area close to 13,100 m². Result: accepted, 13,109.58 m², 0.66 m cut at the start and 1.07 m at the end, 4 points left out

## 2. Docs and checks

- [x] 2.1 Diagram `04-farm-planning.md` 4.2: the closing-overlap step was added, marked **PLANNED**, with this proposal. Remove the banner once it is built, and check that it renders
- [x] 2.2 `uv run ruff check .`, `uv run pytest tests/test_walks.py`, and `openspec validate boundary-walk-closing-overlap --strict`
