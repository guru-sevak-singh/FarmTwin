"""POST /api/device/walks/{walk_id}/finish (spec boundary-walk). Device token only."""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from farmtwin.api.deps import DeviceDep, EngineDep
from farmtwin.services import walks

router = APIRouter(prefix="/api/device", tags=["device"])


class FinishWalk(BaseModel):
    point_count: int = Field(gt=0, description="How many points the phone recorded")


@router.post("/walks/{walk_id}/finish")
def finish_walk(walk_id: uuid.UUID, body: FinishWalk, device: DeviceDep, engine: EngineDep) -> dict:
    with engine.begin() as conn:
        return walks.finish(conn, device.id, walk_id, body.point_count)
