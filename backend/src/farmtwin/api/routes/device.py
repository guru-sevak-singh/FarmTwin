"""GET /api/device/me: a device checks its token and its clock (spec api-access).

Read-only: it stores and changes nothing. Not phone-specific, so any FarmTwin device
(such as the planned ESP32 trackers) can use it the same way.
"""

from datetime import UTC, datetime

from fastapi import APIRouter

from farmtwin.api.deps import DeviceDep
from farmtwin.services.ingest import iso_z

router = APIRouter(prefix="/api/device", tags=["device"])


@router.get("/me")
def device_me(device: DeviceDep) -> dict:
    return {
        "device_id": str(device.id),
        "name": device.name,
        "server_time": iso_z(datetime.now(UTC)),
    }
