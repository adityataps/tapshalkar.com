from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.tools.registry import create_registry

router = APIRouter()


@router.get("/topology")
async def topology(request: Request):
    registry = create_registry(
        settings, request.app.state.http, request.app.state.cache, request.app.state.tokens
    )
    return JSONResponse(
        {
            "graph": registry.topology().model_dump(mode="json"),
            "model": {
                "provider": settings.llm_provider,
                "name": settings.llm_model,
                "configured": bool(settings.llm_provider and settings.llm_model),
            },
        },
        headers={"Cache-Control": "no-store"},
    )
