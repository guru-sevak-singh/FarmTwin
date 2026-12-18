"""Helpers for building synthetic GPS tracks in local metres."""

import math
import uuid
from datetime import UTC, datetime, timedelta

from farmtwin.quality.engine import QPoint

BASE_LAT, BASE_LON = 30.7333, 76.7794
T0 = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)
_M_PER_DEG_LAT = 111_320.0


def at(
    x_m: float,
    y_m: float,
    t_s: float,
    acc: float | None = 5.0,
    received_delay_s=60.0,
    walk_id: uuid.UUID | None = None,
):
    """Point x metres east, y metres north of the base, t seconds after T0."""
    lat = BASE_LAT + y_m / _M_PER_DEG_LAT
    lon = BASE_LON + x_m / (_M_PER_DEG_LAT * math.cos(math.radians(BASE_LAT)))
    t = T0 + timedelta(seconds=t_s)
    return QPoint(
        id=uuid.uuid4(),
        recorded_at=t,
        received_at=t + timedelta(seconds=received_delay_s),
        lat=lat,
        lon=lon,
        accuracy_m=acc,
        walk_id=walk_id,
    )


def ordered(points):
    return sorted(points, key=lambda p: (p.recorded_at, p.id.int))
