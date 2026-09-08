from typing import Annotated

from fastapi import APIRouter, Depends

from datasheet_agent.adapters.health import HealthProbe, HealthReport
from datasheet_agent.config import Settings, get_settings

router = APIRouter(tags=["health"])


def get_health_probe(settings: Annotated[Settings, Depends(get_settings)]) -> HealthProbe:
    return HealthProbe(settings)


@router.get("/health", response_model=HealthReport)
async def health(probe: Annotated[HealthProbe, Depends(get_health_probe)]) -> HealthReport:
    return await probe.probe_all()
