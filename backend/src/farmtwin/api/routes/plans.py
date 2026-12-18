"""Season plan endpoints (spec season-planning). Admin token only (D10)."""

import uuid
from datetime import date

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict

from farmtwin.api.deps import AdminDep, EngineDep
from farmtwin.api.routes.planning_common import created_status
from farmtwin.services import plans

router = APIRouter(prefix="/api/plans", tags=["planning"], dependencies=[AdminDep])


class PlanBody(BaseModel):
    id: uuid.UUID
    agricultural_year: str
    season_type: str
    name: str
    start_date: date | None = None
    end_date: date | None = None

    def fields(self) -> plans.PlanFields:
        return plans.PlanFields(
            self.agricultural_year, self.season_type, self.name, self.start_date, self.end_date
        )


class PlanPatch(BaseModel):
    # Unknown fields are passed on so the service can name them in its error.
    model_config = ConfigDict(extra="allow")
    name: str | None = None
    agricultural_year: str | None = None
    season_type: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    archived: bool | None = None


@router.post("")
def create_plan(body: PlanBody, engine: EngineDep, response: Response) -> dict:
    with engine.begin() as conn:
        result, created = plans.create(conn, body.id, body.fields())
    created_status(response, created)
    return result


@router.get("")
def list_plans(
    engine: EngineDep, agricultural_year: str | None = None, include_archived: bool = False
) -> dict:
    with engine.connect() as conn:
        return {"plans": plans.list_plans(conn, agricultural_year, include_archived)}


@router.get("/{plan_id}")
def get_plan(plan_id: uuid.UUID, engine: EngineDep) -> dict:
    with engine.connect() as conn:
        return plans.get(conn, plan_id)


@router.patch("/{plan_id}")
def patch_plan(plan_id: uuid.UUID, body: PlanPatch, engine: EngineDep) -> dict:
    with engine.begin() as conn:
        return plans.patch(conn, plan_id, body.model_dump(exclude_unset=True))


@router.post("/{source_id}/copy")
def copy_plan(source_id: uuid.UUID, body: PlanBody, engine: EngineDep, response: Response) -> dict:
    with engine.begin() as conn:
        result, created = plans.copy(conn, source_id, body.id, body.fields())
    created_status(response, created)
    return result
