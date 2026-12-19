"""Finishing a boundary walk (spec boundary-walk, design D3).

The polygon is built only from the walk's clean points (no quality flags), in
(recorded_at, id) order, after dropping points within 0.5 m of the previously kept
one. A ring that crosses itself is refused, never repaired, with one exception: a
closing overlap, where the walker stepped past the start and the first and last few
metres of the path cross (change boundary-walk-closing-overlap). That is cut at the
crossing and reported in `closing_overlap`. The walk row is written only when the walk
finishes successfully, and is never changed afterwards.
"""

import json
import math
import uuid
from typing import Any

from pyproj import Geod
from sqlalchemy import Connection, text

from farmtwin.services import areas, quality
from farmtwin.services.errors import ServiceError
from farmtwin.services.geo import GEOJSON_DIGITS, geojson
from farmtwin.services.ingest import iso_z

DEJITTER_M = 0.5
MIN_POINTS = 4
MIN_AREA_M2 = 10.0
# How much path, at each end of the walk, may be cut where the walk closes (design D1).
CLOSING_WINDOW_M = 10.0

_GEOD = Geod(ellps="WGS84")
_EARTH_M_PER_RAD = 6371008.8


def _distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    return _GEOD.inv(a[0], a[1], b[0], b[1])[2]


def dejitter(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """(lon, lat) points with each one closer than 0.5 m to the previously kept point
    dropped; the last is also dropped if it is that close to the first (the ring is
    closed back to the first point anyway)."""
    kept: list[tuple[float, float]] = []
    for p in points:
        if not kept or _distance_m(kept[-1], p) >= DEJITTER_M:
            kept.append(p)
    while len(kept) > 1 and _distance_m(kept[-1], kept[0]) < DEJITTER_M:
        kept.pop()
    return kept


LonLat = tuple[float, float]


def _crossing(a: tuple, b: tuple, c: tuple, d: tuple) -> float | None:
    """Where segment a-b properly crosses segment c-d, as the fraction along a-b, or
    None. Points are (x, y) in metres."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if den == 0:
        return None
    qp = (c[0] - a[0], c[1] - a[1])
    t = (qp[0] * s[1] - qp[1] * s[0]) / den
    u = (qp[0] * r[1] - qp[1] * r[0]) / den
    return t if 0 < t < 1 and 0 < u < 1 else None


def closing_candidates(ring: list[LonLat]) -> list[tuple[list[LonLat], dict[str, Any]]]:
    """Ways to cut a closing overlap from an open ring of (lon, lat) points (design D1,
    D2): for each crossing between a segment in the first CLOSING_WINDOW_M of path and
    one in the last CLOSING_WINDOW_M, the ring from that crossing point round to it
    again, and what was cut. Least path cut first. The window shrinks to a quarter of
    the path on small walks, so the two ends never reach the middle."""
    n = len(ring)
    if n < MIN_POINTS + 1:
        return []
    along = [0.0]  # path length from ring[0] to ring[k]
    for k in range(1, n):
        along.append(along[-1] + _distance_m(ring[k - 1], ring[k]))
    window = min(CLOSING_WINDOW_M, along[-1] / 4)
    head = [i for i in range(n - 1) if along[i] < window]
    tail = [j for j in range(n - 1) if along[-1] - along[j + 1] < window]

    lon0, lat0 = ring[0]
    kx = math.radians(1) * _EARTH_M_PER_RAD * math.cos(math.radians(lat0))
    ky = math.radians(1) * _EARTH_M_PER_RAD
    xy = [((lon - lon0) * kx, (lat - lat0) * ky) for lon, lat in ring]

    out = []
    for i in head:
        for j in tail:
            if j <= i + 1:
                continue
            t = _crossing(xy[i], xy[i + 1], xy[j], xy[j + 1])
            if t is None:
                continue
            x = xy[i][0] + t * (xy[i + 1][0] - xy[i][0])
            y = xy[i][1] + t * (xy[i + 1][1] - xy[i][1])
            point = (lon0 + x / kx, lat0 + y / ky)
            start_m = along[i] + _distance_m(ring[i], point)
            end_m = _distance_m(point, ring[j + 1]) + along[-1] - along[j + 1]
            if start_m > window or end_m > window:
                continue  # the segment starts inside the window but crosses outside it
            cut = {
                "points_dropped": (i + 1) + (n - 1 - j),
                "start_m": round(start_m, 2),
                "end_m": round(end_m, 2),
            }
            out.append(([point, *ring[i + 1 : j + 1]], cut))
    out.sort(key=lambda c: c[1]["start_m"] + c[1]["end_m"])
    return out


def _wkt(ring: list[LonLat]) -> str:
    return "POLYGON((" + ", ".join(f"{lon!r} {lat!r}" for lon, lat in [*ring, ring[0]]) + "))"


def _check(conn: Connection, wkt: str):
    return (
        conn.execute(
            text(
                "SELECT (d).valid, (d).reason, ST_X((d).location) AS lon, "
                "ST_Y((d).location) AS lat, "
                "ST_Area(ST_ForcePolygonCCW(g)::geography) AS area_m2 "
                "FROM (SELECT g, ST_IsValidDetail(g) AS d "
                "      FROM (SELECT ST_GeomFromText(:wkt, 4326) AS g) s) v"
            ),
            {"wkt": wkt},
        )
        .mappings()
        .one()
    )


def _lock(conn: Connection, walk_id: uuid.UUID) -> None:
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"farmtwin-walk:{walk_id}"},
    )


def result_json(row, bigha_m2: float | None) -> dict[str, Any]:
    return {
        "walk_id": str(row["id"]),
        "polygon": geojson(row["polygon_json"]),
        "area": areas.area(row["area_m2"], bigha_m2),
        "points": {
            "total": row["point_count"],
            "clean": row["clean_point_count"],
            "flagged": row["point_count"] - row["clean_point_count"],
        },
        "closing_overlap": row["closing_overlap"],
        "finished_at": iso_z(row["finished_at"]),
    }


_SELECT_WALK = (
    "SELECT id, device_id, point_count, clean_point_count, area_m2, finished_at, "
    "closing_overlap, "
    f"ST_AsGeoJSON(polygon, {GEOJSON_DIGITS}) AS polygon_json FROM walk WHERE id = :w"
)


def finish(
    conn: Connection, device_id: uuid.UUID, walk_id: uuid.UUID, point_count: int
) -> dict[str, Any]:
    _lock(conn, walk_id)
    bigha = quality.load_settings(conn).bigha_m2
    done = conn.execute(text(_SELECT_WALK), {"w": walk_id}).mappings().first()
    if done is not None:
        if done["device_id"] != device_id:
            raise ServiceError(404, "walk_not_found", f"No walk {walk_id} from this device")
        if done["point_count"] == point_count:
            return result_json(done, bigha)  # retried finish: same result
        raise ServiceError(
            409,
            "walk_count_mismatch",
            f"Walk {walk_id} was finished with {done['point_count']} points, not {point_count}",
            stored=done["point_count"],
            expected=point_count,
        )

    stored = conn.execute(
        text("SELECT count(*) FROM gps_point WHERE walk_id = :w AND device_id = :d"),
        {"w": walk_id, "d": device_id},
    ).scalar_one()
    if stored < point_count:
        raise ServiceError(
            409,
            "walk_incomplete",
            f"Only {stored} of {point_count} walk points have arrived; upload the rest first",
            stored=stored,
            expected=point_count,
        )
    if stored > point_count:
        raise ServiceError(
            409,
            "walk_count_mismatch",
            f"{stored} points are stored for this walk, but the phone says {point_count}",
            stored=stored,
            expected=point_count,
        )

    clean = conn.execute(
        text(
            "SELECT p.lon, p.lat FROM gps_point p "
            "LEFT JOIN point_quality q ON q.point_id = p.id "
            "WHERE p.walk_id = :w AND p.device_id = :d AND COALESCE(q.flags, '{}') = '{}' "
            "ORDER BY p.recorded_at, p.id"
        ),
        {"w": walk_id, "d": device_id},
    ).all()
    ring = dejitter([(r[0], r[1]) for r in clean])
    if len(ring) < MIN_POINTS:
        raise ServiceError(
            422,
            "walk_too_small",
            f"Only {len(ring)} distinct clean points; at least {MIN_POINTS} are needed",
            clean_points=len(ring),
        )

    wkt = _wkt(ring)
    check = _check(conn, wkt)
    closing_overlap = None
    if not check["valid"]:
        # The only repair allowed: a closing overlap, if cutting it leaves a valid ring.
        for trimmed, cut in closing_candidates(ring):
            if len(trimmed) < MIN_POINTS:
                continue
            trimmed_check = _check(conn, _wkt(trimmed))
            if trimmed_check["valid"]:
                ring, wkt, check, closing_overlap = trimmed, _wkt(trimmed), trimmed_check, cut
                break
    if not check["valid"]:
        location = {"lat": check["lat"], "lon": check["lon"]} if check["lat"] is not None else None
        raise ServiceError(
            422,
            "walk_self_intersecting",
            "The walk crosses itself; walk the boundary again without crossing your path",
            location=location,
            detail=check["reason"],
        )
    if check["area_m2"] < MIN_AREA_M2:
        raise ServiceError(
            422,
            "walk_too_small",
            f"The walk encloses {check['area_m2']:.1f} m2; at least {MIN_AREA_M2:g} m2 is needed",
            clean_points=len(ring),
            area_m2=check["area_m2"],
        )

    conn.execute(
        text(
            "INSERT INTO walk (id, device_id, point_count, clean_point_count, polygon, area_m2, "
            "finished_at, closing_overlap) "
            "SELECT :w, :d, :n, :c, g, ST_Area(g), now(), CAST(:co AS jsonb) "
            "FROM (SELECT ST_ForcePolygonCCW(ST_GeomFromText(:wkt, 4326))::geography AS g) s"
        ),
        {
            "w": walk_id,
            "d": device_id,
            "n": point_count,
            "c": len(clean),
            "wkt": wkt,
            "co": None if closing_overlap is None else json.dumps(closing_overlap),
        },
    )
    return result_json(conn.execute(text(_SELECT_WALK), {"w": walk_id}).mappings().one(), bigha)


def finished_polygon(conn: Connection, walk_id: uuid.UUID):
    """(polygon as geography, area_m2) of a finished walk, or raise walk_not_finished."""
    row = conn.execute(
        text("SELECT polygon, area_m2 FROM walk WHERE id = :w AND finished_at IS NOT NULL"),
        {"w": walk_id},
    ).first()
    if row is None:
        raise ServiceError(
            409, "walk_not_finished", f"Walk {walk_id} has not been finished successfully"
        )
    return row
