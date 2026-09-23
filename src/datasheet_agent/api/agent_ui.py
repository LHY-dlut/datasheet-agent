from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter(tags=["agent-ui"])
AGENT_WEB_ROOT = Path(__file__).resolve().parent.parent / "web"


@router.get("/agent", include_in_schema=False, response_class=FileResponse)
async def agent_page() -> FileResponse:
    return FileResponse(AGENT_WEB_ROOT / "agent.html")
