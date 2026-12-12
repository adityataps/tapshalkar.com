import pytest


@pytest.mark.asyncio
async def test_shared_admission_leases_expire_and_prevent_duplicate_claims():
    from app.resilience.coordinator import LocalCoordinator, Rejected
    from app.config import Settings

    now = [1000.0]
    coordinator = LocalCoordinator(
        Settings(_env_file=None, chat_global_concurrency=1), clock=lambda: now[0]
    )
    lease = await coordinator.call(
        "admit", {"visitor": "v1", "ip": "ip1", "kind": "chat"}
    )
    with pytest.raises(Rejected):
        await coordinator.call("admit", {"visitor": "v2", "ip": "ip2", "kind": "chat"})
    await coordinator.call("claim", {"lease_id": lease["lease_id"]})
    with pytest.raises(Rejected):
        await coordinator.call("claim", {"lease_id": lease["lease_id"]})
    now[0] += 121
    assert (
        await coordinator.call("admit", {"visitor": "v2", "ip": "ip2", "kind": "chat"})
    )["lease_id"]


@pytest.mark.asyncio
async def test_budget_reservations_are_atomic_and_missing_usage_is_not_refunded():
    from app.resilience.coordinator import LocalCoordinator, Rejected
    from app.config import Settings

    coordinator = LocalCoordinator(
        Settings(_env_file=None, budget_daily_usd=0.01, budget_monthly_usd=1)
    )
    lease = await coordinator.call(
        "admit", {"visitor": "v", "ip": "ip", "kind": "chat"}
    )
    reservation = await coordinator.call(
        "reserve", {"lease_id": lease["lease_id"], "amount": 8000}
    )
    with pytest.raises(Rejected):
        await coordinator.call(
            "reserve", {"lease_id": lease["lease_id"], "amount": 8000}
        )
    await coordinator.call(
        "settle", {"reservation_id": reservation["reservation_id"], "actual": None}
    )
    with pytest.raises(Rejected):
        await coordinator.call(
            "reserve", {"lease_id": lease["lease_id"], "amount": 3000}
        )


@pytest.mark.asyncio
async def test_circuit_breaker_allows_only_one_recovery_probe():
    from app.resilience.coordinator import LocalCoordinator, Rejected
    from app.config import Settings

    now = [1000.0]
    coordinator = LocalCoordinator(Settings(_env_file=None), clock=lambda: now[0])
    for _ in range(3):
        await coordinator.call(
            "report",
            {
                "service": "Spotify",
                "failure": {"code": "temporarily_unavailable", "retryable": True},
            },
        )
    with pytest.raises(Rejected):
        await coordinator.call("check", {"service": "Spotify"})
    now[0] += 61
    await coordinator.call("check", {"service": "Spotify"})
    with pytest.raises(Rejected):
        await coordinator.call("check", {"service": "Spotify"})
    result = await coordinator.call("report", {"service": "Spotify"})
    assert result["service"]["state"] == "healthy"
    assert result["transition"] == "recovered"


def test_gateway_signature_binds_body_and_admission_identity():
    from app.resilience.auth import sign, verify

    headers = sign(
        "secret",
        "POST",
        "/api/chat",
        b"hello",
        lease="l1",
        visitor="v",
        ip="ip",
        now=1000,
    )
    assert verify("secret", "POST", "/api/chat", b"hello", headers, now=1000)
    assert not verify("secret", "POST", "/api/chat", b"other", headers, now=1000)
    assert not verify(
        "secret",
        "POST",
        "/api/chat",
        b"hello",
        {**headers, "x-gateway-lease": "l2"},
        now=1000,
    )
    assert not verify("secret", "POST", "/api/chat", b"hello", headers, now=1100)


@pytest.mark.asyncio
async def test_provider_errors_are_sanitized_and_only_transient_errors_retry():
    import httpx
    from app.config import Settings
    from app.resilience.coordinator import LocalCoordinator
    from app.resilience.services import ServiceManager, ProviderFailure, classify

    request = httpx.Request("GET", "https://example.com/?secret=never-show")
    response = httpx.Response(
        402, request=request, json={"error": {"message": "credit balance too low"}}
    )
    failure = classify(
        httpx.HTTPStatusError("secret", request=request, response=response), "Claude"
    )
    assert failure.code == "billing_unavailable"
    assert "secret" not in str(failure.public())
    calls = []

    async def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("secret")
        return {"data": "ok"}

    cfg = Settings(_env_file=None, retry_base_seconds=0)
    manager = ServiceManager(cfg, LocalCoordinator(cfg))
    events = []
    assert (await manager.run("Spotify", flaky, events.append))["data"] == "ok"
    assert len(calls) == 2
    assert any(e.get("action") == "retry" for e in events)

    async def billing():
        raise httpx.HTTPStatusError("secret", request=request, response=response)

    with pytest.raises(ProviderFailure):
        await manager.run("Claude", billing, events.append)
    assert (await manager.status())["services"][-1]["state"] == "unavailable"


@pytest.mark.asyncio
async def test_open_circuit_serves_cache_without_probing_provider():
    from app.config import Settings
    from app.resilience.coordinator import LocalCoordinator
    from app.resilience.services import ServiceManager
    from app.tools.cache import AsyncTTLCache

    cfg = Settings(_env_file=None)
    coordinator, cache = LocalCoordinator(cfg), AsyncTTLCache()
    calls = []

    async def load():
        calls.append(1)
        return {"source": "Spotify", "data": [1]}

    await cache.get("key", load)
    cache.entries["key"].expires_at = 0
    await coordinator.call(
        "report",
        {"service": "Spotify", "failure": {"code": "rate_limited", "retry_after": 60}},
    )
    result = await ServiceManager(cfg, coordinator).run(
        "Spotify", lambda: cache.get("key", load), allow_cached=True
    )
    assert result["cache_status"] == "stale"
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_open_model_circuit_never_invokes_model_even_for_cache_fallback():
    from app.config import Settings
    from app.resilience.coordinator import LocalCoordinator
    from app.resilience.services import ServiceManager, ProviderFailure

    cfg = Settings(_env_file=None)
    coordinator = LocalCoordinator(cfg)
    await coordinator.call(
        "report", {"service": "Model", "failure": {"code": "billing_unavailable"}}
    )

    async def model():
        pytest.fail("Open model circuit must not call the paid provider")

    with pytest.raises(ProviderFailure):
        await ServiceManager(cfg, coordinator).run("Model", model)


@pytest.mark.asyncio
async def test_model_falls_back_before_output_but_keeps_partial_reply_on_failure():
    import json
    import httpx
    from langchain_core.messages import AIMessageChunk
    from app.agent.runtime import run_chat_stream
    from app.agent.schema import ChatRequest
    from app.config import Settings
    from app.tools.registry import ToolRegistry

    class Failed:
        def __init__(self, partial=False):
            self.partial = partial

        def bind_tools(self, tools, **kwargs):
            return self

        async def astream(self, messages):
            if self.partial:
                yield AIMessageChunk(content="Partial reply")
            request = httpx.Request("POST", "https://example.com/")
            raise httpx.HTTPStatusError(
                "secret", request=request, response=httpx.Response(402, request=request)
            )

    class Fallback:
        used = False

        def bind_tools(self, tools, **kwargs):
            return self

        async def astream(self, messages):
            self.used = True
            yield AIMessageChunk(content="Fallback reply")

    cfg = Settings(
        _env_file=None, fallback_provider="openai", fallback_model="configured-fallback"
    )
    request = ChatRequest(messages=[{"role": "user", "content": "hello"}])
    fallback = Fallback()
    events = [
        json.loads(e[6:])
        async for e in run_chat_stream(
            request, cfg, ToolRegistry(), model=Failed(), fallback_model=fallback
        )
    ]
    assert fallback.used
    assert events[-1]["status"] == "success"
    assert any(e.get("action") == "fallback" for e in events)
    fallback = Fallback()
    events = [
        json.loads(e[6:])
        async for e in run_chat_stream(
            request, cfg, ToolRegistry(), model=Failed(True), fallback_model=fallback
        )
    ]
    assert not fallback.used
    assert events[-1]["status"] == "error"
    assert "".join(e["delta"] for e in events if e["type"] == "text") == "Partial reply"


def test_production_rejects_unsigned_tampered_and_replayed_admissions(monkeypatch):
    import json
    from fastapi.testclient import TestClient
    from app.main import app
    from app.config import Settings, settings
    from app.resilience.auth import sign
    from app.resilience.coordinator import LocalCoordinator

    monkeypatch.setattr(settings, "gateway_required", True)
    monkeypatch.setattr(
        settings, "gateway_shared_secret", "test-secret-at-least-thirty-two-characters"
    )
    coordinator = LocalCoordinator(Settings(_env_file=None))
    monkeypatch.setattr("app.main.create_coordinator", lambda *args: coordinator)

    async def stream(*args, **kwargs):
        yield 'data: {"type":"done","status":"success"}\n\n'

    monkeypatch.setattr("app.routers.chat.run_chat_stream", stream)
    with TestClient(app) as client:
        assert client.get("/api/topology").status_code == 403
        lease = client.portal.call(
            coordinator.call,
            "admit",
            {"kind": "chat", "ip": "ip", "visitor": "visitor"},
        )
        body = json.dumps({"messages": [{"role": "user", "content": "hello"}]}).encode()
        headers = sign(
            settings.gateway_shared_secret,
            "POST",
            "/api/chat",
            body,
            lease=lease["lease_id"],
            visitor="visitor",
            ip="ip",
        )
        assert (
            client.post(
                "/api/chat",
                content=body,
                headers={
                    **headers,
                    "x-gateway-visitor": "changed",
                    "Content-Type": "application/json",
                },
            ).status_code
            == 403
        )
        response = client.post(
            "/api/chat",
            content=body,
            headers={**headers, "Content-Type": "application/json"},
        )
        assert response.status_code == 200
        assert (
            client.post(
                "/api/chat",
                content=body,
                headers={**headers, "Content-Type": "application/json"},
            ).status_code
            != 200
        )


@pytest.mark.asyncio
async def test_recovery_probe_bypasses_fresh_cache_before_marking_service_healthy():
    from app.config import Settings
    from app.resilience.coordinator import LocalCoordinator
    from app.resilience.services import ServiceManager
    from app.tools.cache import AsyncTTLCache

    cfg = Settings(_env_file=None, provider_retries=0)
    now = [1000.0]
    coordinator = LocalCoordinator(cfg, clock=lambda: now[0])
    cache = AsyncTTLCache()
    calls = []

    async def load():
        calls.append(1)
        return {"source": "Spotify", "data": "fresh"}

    await cache.get("music", load, ttl=180)
    await coordinator.call(
        "report",
        {"service": "Spotify", "failure": {"code": "rate_limited", "retry_after": 60}},
    )
    now[0] += 61
    await ServiceManager(cfg, coordinator).run(
        "Spotify", lambda: cache.get("music", load, ttl=180), allow_cached=True
    )
    assert len(calls) == 2
    assert (await coordinator.call("status", {}))["services"][0]["state"] == "healthy"


def test_wrapped_provider_errors_keep_original_status_and_retry_timing():
    import httpx
    from app.resilience.services import classify

    response = httpx.Response(
        429,
        headers={"Retry-After": "120"},
        request=httpx.Request("GET", "https://example.com/"),
    )
    original = httpx.HTTPStatusError(
        "private", request=response.request, response=response
    )
    wrapped = RuntimeError("wrapped private error")
    wrapped.__cause__ = original
    failure = classify(wrapped, "Gemini")
    assert failure.code == "rate_limited"
    assert failure.retry_after == 120
    original.response = httpx.Response(401, request=response.request)
    assert classify(wrapped, "Gemini").code == "reconnect_required"


@pytest.mark.asyncio
async def test_authored_tools_preserve_cache_provenance_during_open_circuit():
    import httpx
    from app.config import Settings
    from app.resilience.coordinator import LocalCoordinator
    from app.resilience.services import ServiceManager
    from app.tools.cache import AsyncTTLCache
    from app.tools.registry import create_registry

    cfg = Settings(
        _env_file=None, website_repo="owner/site", resume_repo="owner/resume"
    )
    cache = AsyncTTLCache()
    common = {
        "source_commit": "abc",
        "observed_at": "2026-12-01T12:00:00Z",
        "entries": [],
    }

    async def website():
        return {
            **common,
            "source": "owner/site",
            "bio": "An authored bio",
            "writing": [],
        }

    async def resume():
        return {**common, "source": "owner/resume"}

    await cache.get("website:owner/site", website)
    await cache.get("resume:owner/resume", resume)
    coordinator = LocalCoordinator(cfg)
    await coordinator.call(
        "report",
        {"service": "GitHub", "failure": {"code": "rate_limited", "retry_after": 60}},
    )
    async with httpx.AsyncClient() as client:
        registry = create_registry(cfg, client, cache)
        manager = ServiceManager(cfg, coordinator)
        for name in ["get_bio", "search_career", "search_writing"]:
            result = await manager.run(
                "GitHub", lambda: registry.execute(name, {}), allow_cached=True
            )
            assert result["cache_status"] == "hit"
            assert result["observed_at"] == "2026-12-01T12:00:00Z"


@pytest.mark.asyncio
async def test_tool_retries_have_correlated_server_timestamps():
    import json
    import httpx
    from langchain_core.messages import AIMessageChunk
    from app.agent.runtime import run_chat_stream
    from app.agent.schema import ChatRequest
    from app.config import Settings
    from app.tools.registry import ToolRegistry, ToolSpec, Args

    calls = []

    async def lookup():
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("private")
        return {"source": "Test", "data": "ok"}

    class Model:
        def bind_tools(self, tools, **kwargs):
            return self

        async def astream(self, messages):
            if not calls:
                yield AIMessageChunk(
                    content="",
                    tool_calls=[{"name": "lookup", "id": "lookup", "args": {}}],
                )
            else:
                yield AIMessageChunk(content="Done")

    registry = ToolRegistry(
        [ToolSpec("lookup", "Lookup", "Read", "projects", "Test", Args, lookup)]
    )
    events = [
        json.loads(e[6:])
        async for e in run_chat_stream(
            ChatRequest(messages=[{"role": "user", "content": "lookup"}]),
            Settings(_env_file=None, retry_base_seconds=0),
            registry,
            model=Model(),
        )
    ]
    retry = next(e for e in events if e.get("action") == "retry")
    assert retry["at_ms"] > 0
    assert retry["edge_id"] == "uses:lookup"
    assert events[-1]["status"] == "success"


@pytest.mark.asyncio
async def test_model_deadline_and_unpriced_budget_fail_closed_before_extra_work():
    import asyncio
    import json
    from langchain_core.messages import AIMessageChunk
    from app.agent.runtime import run_chat_stream
    from app.agent.schema import ChatRequest
    from app.config import Settings
    from app.tools.registry import ToolRegistry

    class Model:
        calls = 0

        def bind_tools(self, tools, **kwargs):
            return self

        async def astream(self, messages):
            self.calls += 1
            await asyncio.sleep(1)
            yield AIMessageChunk(content="Too late")

    request = ChatRequest(messages=[{"role": "user", "content": "hello"}])
    model = Model()
    cfg = Settings(_env_file=None).model_copy(update={"run_timeout_seconds": 0.02})
    events = [
        json.loads(e[6:])
        async for e in run_chat_stream(request, cfg, ToolRegistry(), model=model)
    ]
    assert events[-1]["status"] == "error"
    assert events[-1]["duration_ms"] < 500
    assert {e["id"] for e in events if e["type"] == "span_start"} == {
        e["id"] for e in events if e["type"] == "span_end"
    }
    model = Model()
    cfg = Settings(_env_file=None, budget_daily_usd=1)
    events = [
        json.loads(e[6:])
        async for e in run_chat_stream(request, cfg, ToolRegistry(), model=model)
    ]
    assert model.calls == 0
    assert events[-1]["status"] == "error"
    assert any(
        e.get("failure", {}).get("code") == "configuration_error" for e in events
    )


@pytest.mark.parametrize(
    "status,expected", [(401, "reconnect_required"), (429, "rate_limited")]
)
def test_installed_gemini_adapter_preserves_actionable_errors(status, expected):
    from google.genai.errors import ClientError
    from langchain_google_genai.chat_models import _handle_client_error
    from app.resilience.services import classify

    try:
        _handle_client_error(
            ClientError(status, {"error": {"message": "private", "status": "TEST"}}), {}
        )
    except Exception as error:
        assert classify(error, "Gemini").code == expected
    else:
        pytest.fail("Expected wrapped provider error")
