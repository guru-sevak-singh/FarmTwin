"""Farm and farm boundary endpoints (spec farm-boundary). Admin token only (D10)."""

import uuid

from fastapi import APIRouter, Response
from pydantic import BaseModel

from farmtwin.api.deps import AdminDep, EngineDep
from farmtwin.api.routes.planning_common import created_status
from farmtwin.services import farm

router = APIRouter(prefix="/api/farm", tags=["planning"], dependencies=[AdminDep])


class FarmBody(BaseModel):
    name: str
    timezone: str | None = None  # default Asia/Kolkata when the farm is created


class BoundaryBody(BaseModel):
    id: uuid.UUID
    walk_id: uuid.UUID


@router.put("")
def put_farm(body: FarmBody, engine: EngineDep) -> dict:
    with engine.begin() as conn:
        return farm.put(conn, body.name, body.timezone)


@router.get("")
def get_farm(engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return farm.get(conn)


@router.post("/boundaries")
def add_boundary(body: BoundaryBody, engine: EngineDep, response: Response) -> dict:
    with engine.begin() as conn:
        result, created = farm.add_boundary(conn, body.id, body.walk_id)
    created_status(response, created)
    return result


@router.get("/boundaries")
def list_boundaries(engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return {"boundaries": farm.list_boundaries(conn)}
