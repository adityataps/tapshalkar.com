from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.tools.content import GitContentLoader

router = APIRouter()


@router.get("/timeline")
async def timeline(request: Request):
    loader = GitContentLoader(
        request.app.state.http,
        request.app.state.cache,
        settings.resume_repo,
        settings.website_repo,
        settings.github_token,
        settings.content_cache_seconds,
        settings.content_stale_seconds,
    )
    try:
        data = await loader.timeline()
    except Exception:
        raise HTTPException(
            502, "Timeline sources are temporarily unavailable. Please try again."
        ) from None
    return JSONResponse(data, headers={"Cache-Control": "public, max-age=60"})
