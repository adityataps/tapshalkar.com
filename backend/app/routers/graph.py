from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.tools.registry import create_registry

router = APIRouter()


@router.get("/topology")
async def topology(request: Request):
    registry = create_registry(
        settings,
        request.app.state.http,
        request.app.state.cache,
        request.app.state.tokens,
    )
    from app.resilience.coordinator import Rejected

    try:
        status = await request.app.state.services.status()
    except Rejected:
        status = {"services": [], "status_unavailable": True}
    return JSONResponse(
        {
            "graph": registry.topology().model_dump(mode="json"),
            **status,
            "model": {
                "provider": settings.llm_provider,
                "name": settings.llm_model,
                "configured": bool(settings.llm_provider and settings.llm_model),
                "fallback_provider": settings.fallback_provider,
                "fallback_name": settings.fallback_model,
            },
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/status")
async def service_status(request: Request):
    from app.resilience.coordinator import Rejected
    from app.resilience.requests import rejected

    try:
        return JSONResponse(
            await request.app.state.services.status(),
            headers={"Cache-Control": "no-store"},
        )
    except Rejected as error:
        return rejected(error)
