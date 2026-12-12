"""History and overview endpoints (spec track-history)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from farmtwin.api.deps import AdminDep, EngineDep
from farmtwin.api.errors import APIError
from farmtwin.services import history, quality

router = APIRouter(prefix="/api", tags=["history"], dependencies=[AdminDep])


def _utc(value: str, name: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        raise APIError(422, "invalid_time", f"{name} is not an ISO-8601 date-time") from None
    if dt.utcoffset() is None:
        raise APIError(422, "time_without_timezone", f"{name} needs a UTC offset, e.g. Z")
    return dt


@router.get("/history/points")
def history_points(
    engine: EngineDep,
    from_: Annotated[str, Query(alias="from")],
    to: str,
    device_id: uuid.UUID | None = None,
    machine_id: uuid.UUID | None = None,
    clean: bool = False,
    limit: Annotated[int, Query(ge=1, le=history.MAX_LIMIT)] = history.DEFAULT_LIMIT,
    cursor: str | None = None,
) -> dict:
    if (device_id is None) == (machine_id is None):
        raise APIError(422, "one_selector_required", "Give exactly one of device_id, machine_id")
    start, end = _utc(from_, "from"), _utc(to, "to")
    if end <= start:
        raise APIError(422, "empty_range", "'to' must be after 'from'")
    if end - start > history.MAX_RANGE:
        raise APIError(422, "range_too_long", "The range may be at most 31 days")
    try:
        cur = history.Cursor.decode(cursor) if cursor else None
    except history.CursorError:
        raise APIError(422, "invalid_cursor", "The cursor is not valid") from None
    with engine.connect() as conn:
        table, key = ("device", device_id) if device_id else ("machine", machine_id)
        if conn.exec_driver_sql(f"SELECT 1 FROM {table} WHERE id = %s", (key,)).first() is None:
            raise APIError(404, f"{table}_not_found", f"No {table} {key}")
        page = history.track(
            conn,
            device_id=device_id,
            machine_id=machine_id,
            start=start,
            end=end,
            clean=clean,
            limit=limit,
            cursor=cur,
            segment_gap_s=quality.load_settings(conn).segment_gap_s,
        )
    return {"points": page.points, "next_cursor": page.next_cursor}


@router.get("/devices")
def list_devices(engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return {"devices": history.devices_overview(conn)}


@router.get("/latest")
def latest(engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return {"latest": history.latest_clean(conn)}
