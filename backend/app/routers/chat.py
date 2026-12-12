from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.agent.runtime import run_chat_stream
from app.agent.schema import ChatRequest
from app.config import settings
from app.core.limiter import limiter
from app.tools.registry import create_registry

router = APIRouter()


@router.post("/chat")
@limiter.limit("10/minute")
async def chat(request: Request, body: ChatRequest) -> StreamingResponse:
    registry = create_registry(
        settings, request.app.state.http, request.app.state.cache, request.app.state.tokens
    )
    return StreamingResponse(
        run_chat_stream(body, settings, registry),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
