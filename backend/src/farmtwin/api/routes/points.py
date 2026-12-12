"""POST /api/device/points (spec gps-ingestion)."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Request

from farmtwin.api.deps import DeviceDep, EngineDep
from farmtwin.api.errors import APIError
from farmtwin.ingest.validation import MAX_BATCH
from farmtwin.services import ingest

router = APIRouter(prefix="/api/device", tags=["device"])

MAX_BODY_BYTES = 2_000_000  # ~500 points need well under 1 MB


@router.post("/points")
def upload_points(
    request: Request,
    device: DeviceDep,
    engine: EngineDep,
    # validated by hand, so one bad point never fails the whole batch
    payload: Annotated[Any, Body()],
) -> dict:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise APIError(413, "body_too_large", f"Request body over {MAX_BODY_BYTES} bytes")
    if not isinstance(payload, dict) or not isinstance(payload.get("points"), list):
        raise APIError(422, "invalid_body", 'Body must be {"points": [...]}')
    points = payload["points"]
    if not points:
        raise APIError(422, "empty_batch", "A batch must hold at least 1 point")
    if len(points) > MAX_BATCH:
        raise APIError(
            413, "batch_too_large", f"At most {MAX_BATCH} points per request, got {len(points)}"
        )
    with engine.begin() as conn:
        result = ingest.upload(conn, device.id, points)
    live = getattr(request.app.state, "live", None)
    if live is not None:  # after commit: clients never see rolled-back points
        live.publish_upload_from_thread(result)
    return result.response()
