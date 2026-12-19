# Design

## Context

`walks.finish` builds the ring from the walk's clean points (in time order, with dejitter at 0.5 m) and closes it back to the first point. It then asks PostGIS `ST_IsValidDetail` whether the ring is valid, and refuses any invalid ring. See proposal.md for why a closing overlap must not be refused.

## Goals / Non-Goals

**Goals:**
- Accept a walk whose only crossings come from overshooting the start, with the polygon's accuracy unchanged.
- Refuse every other crossing, exactly as today.

**Non-Goals:**
- Repairing any other kind of crossing: figure-eights, loops in the middle, or GPS spikes the quality flags missed.
- Snapping or smoothing points.
- Showing `closing_overlap` on the phone. It can come in a later phone change.

## Decisions

### D1. Look only at the first and last 10 m of path
The head is the run of ring points from the first point until 10 m of path has been walked. The tail is the same run counted back from the last point. Only crossings between a head segment and a tail segment count as a closing overlap. Path length is measured on the WGS84 ellipsoid (pyproj `Geod`, the same as dejitter).

Why 10 m: the first real walk's crossing was 0.7 m from the start, and phone accuracy outdoors is 3 to 5 m. 10 m covers a few steps of overshoot plus GPS error. Even at its largest, cutting up to 10 m at each end changes the area by far less than walking the boundary again would. `CLOSING_WINDOW_M` is a named constant in `walks.py`.

Alternative considered: a closing tolerance measured as straight-line distance from the first point. Rejected because a narrow field could have a genuine far-side crossing within 10 m of the start. Path length along the walk is a stricter test.

### D2. Find crossings in a local plane, cut at the crossing point
Head and tail segments are projected to a local east-north plane centred on the first point (equirectangular projection, error well under 1 mm over 20 m). Every pair of a head segment and a tail segment is tested for a proper crossing. For each crossing, the trimmed ring is [crossing point, points after the head segment … points up to the tail segment], and it closes back to the crossing point.

Candidates are tried in order of least path cut. The first one that `ST_IsValidDetail` accepts wins. If none is valid, the original ring's error is returned, with its location, exactly as today. The usual cases need only a single trial: one crossing, or no crossing in the window.

Alternative considered: PostGIS `ST_MakeValid`. Rejected because it repairs any crossing silently and can return a multipolygon, which is exactly what the spec forbids.

### D3. Report the trim; store the walk unchanged
`closing_overlap` = `{"points_dropped": n, "start_m": a, "end_m": b}`, with metres rounded to 0.01. It is computed when the walk is finished and stored with the walk, so a retried finish returns the identical result. This needs one nullable `jsonb` column on `walk` (Alembic migration). Raw `gps_point` rows are never touched.

The point counts (total, clean, flagged) stay counts of the walk's points, not of the ring's vertices. Dejitter already makes those differ.

## Risks / Trade-offs

- [A real crossing near the start, such as a field corner walked twice, gets trimmed instead of refused] → Only crossings within 10 m of path at both ends qualify, and the trim is reported in the result.
- [A trimmed walk also has a crossing elsewhere] → The trimmed ring is checked again with `ST_IsValidDetail`. If it is still invalid, the walk is refused.
- [Migration on the production database] → The migration only adds a nullable column with no default. Rollback drops it.

## Migration Plan

1. Run the Alembic migration that adds `walk.closing_overlap jsonb NULL`. Old walks keep `null`, which is correct, because nothing was trimmed.
2. Deploy as usual: merging into `main` redeploys Render.
3. Rollback: revert the code and run the migration's downgrade.
