import asyncio
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.agent.runtime import run_chat_stream
from app.agent.schema import ChatRequest
from app.config import settings
from app.core.limiter import limiter
from app.tools.registry import create_registry
from app.resilience.requests import admit, rejected
from app.resilience.coordinator import Rejected

router = APIRouter()


@router.post("/chat")
@limiter.limit(lambda: f"{settings.chat_requests_per_minute}/minute")
async def chat(request: Request, body: ChatRequest):
    try:
        lease = await admit(request, "chat")
    except Rejected as error:
        return rejected(error)
    registry = create_registry(
        settings,
        request.app.state.http,
        request.app.state.cache,
        request.app.state.tokens,
    )

    async def stream():
        try:
            async for event in run_chat_stream(
                body,
                settings.model_copy(
                    update={
                        "run_timeout_seconds": max(
                            1,
                            min(
                                settings.run_timeout_seconds,
                                request.state.admission_timeout,
                            ),
                        )
                    }
                ),
                registry,
                services=request.app.state.services,
                lease_id=lease,
            ):
                yield event
        finally:
            try:
                await asyncio.shield(
                    request.app.state.coordinator.call("release", {"lease_id": lease})
                )
            except Rejected:
                pass

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
