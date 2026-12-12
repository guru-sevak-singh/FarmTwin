"""GET /api/machines (spec machine-registry)."""

from fastapi import APIRouter

from farmtwin.api.deps import AdminDep, EngineDep
from farmtwin.services import machines

router = APIRouter(prefix="/api", tags=["machines"], dependencies=[AdminDep])


@router.get("/machines")
def list_machines(engine: EngineDep) -> dict:
    with engine.connect() as conn:
        rows = machines.list_all(conn)
    return {
        "machines": [
            {"id": str(m.id), "name": m.name, "type": m.type, "max_speed_kmh": m.max_speed_kmh}
            for m in rows
        ]
    }
