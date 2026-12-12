import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.config import settings
from app.core.limiter import limiter
from app.routers import chat, contact, graph, health, timeline
from app.tools.cache import AsyncTTLCache
from app.tools.oauth import TokenManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# HTTP request logs may contain query-string credentials used by upstream APIs.
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        app.state.http = client
        app.state.cache = AsyncTTLCache()
        app.state.tokens = TokenManager(client, settings)
        yield


app = FastAPI(title="Aditya's portfolio API", docs_url=None, redoc_url=None, lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=settings.allowed_origin_pattern,
    allow_origins=["http://localhost:3000", "http://localhost:3010"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def bound_chat_body(request: Request, call_next):
    if request.url.path == "/api/chat" and request.method == "POST":
        chunks, length = [], 0
        async for chunk in request.stream():
            length += len(chunk)
            if length > 512_000:
                return JSONResponse({"detail": "Chat request is too large"}, status_code=413)
            chunks.append(chunk)
        request._body = b"".join(chunks)
    return await call_next(request)


app.include_router(health.router)
app.include_router(graph.router, prefix="/api")
app.include_router(timeline.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(contact.router, prefix="/api")
