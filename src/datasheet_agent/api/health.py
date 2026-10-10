from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from datasheet_agent.adapters.health import HealthProbe, HealthReport

router = APIRouter(tags=["health"])


def get_health_probe(request: Request) -> HealthProbe:
    return HealthProbe(request.app.state.settings)


@router.get("/health", response_model=HealthReport)
async def health(probe: Annotated[HealthProbe, Depends(get_health_probe)]) -> HealthReport:
    return await probe.probe_all()


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready")
async def ready(probe: Annotated[HealthProbe, Depends(get_health_probe)]) -> JSONResponse:
    report = await probe.probe_storage()
    return JSONResponse(
        report.model_dump(mode="json"),
        status_code=200 if report.status == "healthy" else 503,
    )
