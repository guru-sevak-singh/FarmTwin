"""GET /api/units (spec area-units). Admin token, like every non-device endpoint."""

from fastapi import APIRouter

from farmtwin.api.deps import AdminDep, EngineDep
from farmtwin.services import areas, quality

router = APIRouter(prefix="/api", tags=["planning"], dependencies=[AdminDep])


@router.get("/units")
def list_units(engine: EngineDep) -> dict:
    with engine.connect() as conn:
        bigha = quality.load_settings(conn).bigha_m2
    return {"units": areas.units(bigha)}
