import asyncio
import json

from datasheet_agent.adapters.health import HealthProbe, OverallState
from datasheet_agent.config import get_settings


async def check() -> int:
    report = await HealthProbe(get_settings()).probe_all()
    print(json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2))
    return 1 if report.status is OverallState.UNHEALTHY else 0


def run() -> None:
    raise SystemExit(asyncio.run(check()))


if __name__ == "__main__":
    run()
