"""Section endpoints (spec field-sections). Admin token only (D10)."""

import uuid
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict

from farmtwin.api.deps import AdminDep, EngineDep
from farmtwin.api.routes.planning_common import created_status
from farmtwin.services import sections, status

router = APIRouter(prefix="/api", tags=["planning"], dependencies=[AdminDep])


class SectionBody(BaseModel):
    id: uuid.UUID
    name: str | None = None
    crop: Any = None  # checked by the service, so errors carry FarmTwin codes
    purpose: Any = None
    walk_id: uuid.UUID


class SectionPatch(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str | None = None
    crop: Any = None
    purpose: Any = None


class BoundaryBody(BaseModel):
    id: uuid.UUID
    walk_id: uuid.UUID


@router.post("/plans/{plan_id}/sections")
def add_section(
    plan_id: uuid.UUID, body: SectionBody, engine: EngineDep, response: Response
) -> dict:
    with engine.begin() as conn:
        result, created = sections.add(
            conn, plan_id, body.id, body.name, body.crop, body.purpose, body.walk_id
        )
    created_status(response, created)
    return result


@router.get("/sections/{section_id}")
def get_section(section_id: uuid.UUID, engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return sections.get(conn, section_id)


@router.patch("/sections/{section_id}")
def patch_section(section_id: uuid.UUID, body: SectionPatch, engine: EngineDep) -> dict:
    with engine.begin() as conn:
        return sections.patch(conn, section_id, body.model_dump(exclude_unset=True))


@router.put("/sections/{section_id}/boundary")
def replace_boundary(
    section_id: uuid.UUID, body: BoundaryBody, engine: EngineDep, response: Response
) -> dict:
    with engine.begin() as conn:
        result, created = sections.replace_boundary(conn, section_id, body.id, body.walk_id)
    created_status(response, created)
    return result


@router.get("/sections/{section_id}/boundaries")
def boundary_history(section_id: uuid.UUID, engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return {"boundaries": sections.boundaries(conn, section_id)}


@router.post("/sections/{section_id}/remove")
def remove_section(section_id: uuid.UUID, engine: EngineDep) -> dict:
    with engine.begin() as conn:
        return sections.remove(conn, section_id)


# --- status log (spec section-status) -----------------------------------------------


class EventBody(BaseModel):
    id: uuid.UUID
    status: Any = None
    retracts: uuid.UUID | None = None
    happened_at: Any = None
    entered_at: Any = None
    note: Any = None


@router.post("/sections/{section_id}/events")
def append_event(
    section_id: uuid.UUID, body: EventBody, engine: EngineDep, response: Response
) -> dict:
    with engine.begin() as conn:
        result, created = status.append(conn, section_id, body.model_dump())
    created_status(response, created)
    return result


@router.get("/sections/{section_id}/events")
def event_history(section_id: uuid.UUID, engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return {"events": status.history(conn, section_id)}
