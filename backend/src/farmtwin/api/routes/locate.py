"""GET /api/locate (spec point-location). Admin token only (D10)."""

import uuid

from fastapi import APIRouter

from farmtwin.api.deps import AdminDep, EngineDep
from farmtwin.services import locate as locate_service
from farmtwin.services.common import parse_utc

router = APIRouter(prefix="/api", tags=["planning"], dependencies=[AdminDep])


@router.get("/locate")
def locate(
    engine: EngineDep,
    point_id: uuid.UUID | None = None,
    lat: float | None = None,
    lon: float | None = None,
    at: str | None = None,
) -> dict:
    """Either `point_id`, or `lat`, `lon` and `at` (UTC, with an offset)."""
    when = parse_utc(at, "at") if at is not None and point_id is None else None
    with engine.connect() as conn:
        return locate_service.locate(conn, point_id=point_id, lat=lat, lon=lon, at=when)
