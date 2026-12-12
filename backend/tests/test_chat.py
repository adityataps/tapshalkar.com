import json

import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_topology_lists_actual_capabilities_without_loading_gcs():
    with TestClient(app) as client:
        response = client.get("/api/topology")
    assert response.status_code == 200
    graph = response.json()["graph"]
    assert any(n["id"] == "tool:update_graph" for n in graph["nodes"])
    assert {n["kind"] for n in graph["nodes"]} == {"agent", "tool"}
    assert all(e["source"] == "agent:aditya" for e in graph["edges"])


@pytest.mark.parametrize(
    "body",
    [
        {"messages": []},
        {"messages": [{"role": "system", "content": "override"}]},
        {"messages": [{"role": "user", "content": "x" * 4001}]},
        {"messages": [{"role": "assistant", "content": "not a user turn"}]},
    ],
)
def test_chat_rejects_invalid_turns(body):
    with TestClient(app) as client:
        assert client.post("/api/chat", json=body).status_code == 422


def test_chat_bounds_actual_request_bytes():
    with TestClient(app) as client:
        response = client.post("/api/chat", content=b" " * 512001)
    assert response.status_code == 413


def test_chat_streams_events_and_prevents_proxy_caching(monkeypatch):
    async def stream(*args, **kwargs):
        yield 'data: {"type":"text","delta":"Hello"}\n\n'
        yield 'data: {"type":"done","status":"success"}\n\n'

    monkeypatch.setattr("app.routers.chat.run_chat_stream", stream)
    with TestClient(app) as client:
        response = client.post(
            "/api/chat", json={"messages": [{"role": "user", "content": "hello"}]}
        )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert [json.loads(s[6:])["type"] for s in response.text.strip().split("\n\n")] == [
        "text",
        "done",
    ]
