import asyncio
import json

import pytest
from langchain_core.messages import AIMessageChunk

from app.config import Settings


class ScriptedModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.inputs = []
        self.bindings = []

    def bind_tools(self, tools, **kwargs):
        self.bindings.append(kwargs)
        return self

    async def astream(self, messages):
        self.inputs.append(messages)
        yield next(self.responses)


async def collect(request, registry, model, **config):
    from app.agent.runtime import run_chat_stream

    return [
        json.loads(event[6:].strip())
        async for event in run_chat_stream(
            request, Settings(_env_file=None, **config), registry, model=model
        )
    ]


@pytest.mark.asyncio
async def test_reasoning_only_response_gets_one_final_answer_retry():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    thinking = {"type": "thinking", "thinking": "Private reasoning", "signature": "signed"}
    model = ScriptedModel([
        AIMessageChunk(content=[thinking], response_metadata={"stop_reason": "max_tokens"}),
        AIMessageChunk(content="Lately I've been listening to electronic music."),
    ])
    events = await collect(
        ChatRequest(messages=[{"role": "user", "content": "what about music?"}]),
        ToolRegistry(), model,
    )
    assert len(model.inputs) == 2
    assert model.bindings[-1]["tool_choice"] == "none"
    assert thinking in model.inputs[-1][-2].content
    assert events[-1]["status"] == "success"
    assert any(e.get("action") == "retry" and e.get("reason") == "empty_model_response" for e in events)
    assert any(e["type"] == "text" and "electronic music" in e["delta"] for e in events)
    assert not any("Private reasoning" in e.get("delta", "") for e in events)
    first = next(e for e in events if e["type"] == "span_end")
    assert first["output"]["stop_reason"] == "max_tokens"


@pytest.mark.asyncio
async def test_repeated_empty_responses_end_with_an_error_not_silent_success():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    model = ScriptedModel([AIMessageChunk(content=""), AIMessageChunk(content="")])
    events = await collect(
        ChatRequest(messages=[{"role": "user", "content": "what about music?"}]),
        ToolRegistry(), model,
    )
    assert len(model.inputs) == 2
    assert events[-1]["status"] == "error"
    assert any(e["type"] == "error" and e["message"] for e in events)
    assert next(e for e in events if e["type"] == "error")["failure"]["code"] == "empty_response"


@pytest.mark.asyncio
async def test_model_factory_uses_the_configured_provider_and_model(monkeypatch):
    from app.agent.models import create_model

    monkeypatch.setattr("app.agent.models.init_chat_model", lambda **values: values)
    result = create_model(
        Settings(
            _env_file=None,
            llm_provider="openai",
            llm_model="configured-model",
            openai_api_key="secret",
        )
    )
    assert result["model"] == "configured-model"
    assert result["model_provider"] == "openai"
    assert result["api_key"] == "secret"


@pytest.mark.asyncio
async def test_independent_tools_run_in_parallel_with_correlated_spans():
    from app.agent.schema import ChatRequest
    from app.tools.registry import Args, ToolRegistry, ToolSpec

    started = set()
    both_started = asyncio.Event()

    def handler(name):
        async def run():
            started.add(name)
            if len(started) == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), timeout=1)
            return {"source": name, "data": [name]}

        return run

    registry = ToolRegistry(
        [
            ToolSpec(
                name, name, "Fetch a source", "projects", "Test", Args, handler(name)
            )
            for name in ("first", "second")
        ]
    )
    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {"name": n, "args": {}, "id": n} for n in ("first", "second")
                ],
            ),
            AIMessageChunk(content="Here is the answer."),
        ]
    )
    events = await collect(
        ChatRequest(
            messages=[{"id": "m1", "role": "user", "content": "compare sources"}]
        ),
        registry,
        model,
    )
    starts = [e for e in events if e["type"] == "span_start" and e["kind"] == "tool"]
    ends = [
        e
        for e in events
        if e["type"] == "span_end" and e["id"] in {s["id"] for s in starts}
    ]
    assert len(starts) == len(ends) == 2
    assert {s["edge_id"] for s in starts} == {"uses:first", "uses:second"}
    assert max(s["start_ms"] for s in starts) <= min(e["end_ms"] for e in ends)
    assert all(e["status"] == "success" for e in ends)
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "success"
    assert "Here is the answer." == "".join(
        e["delta"] for e in events if e["type"] == "text"
    )


@pytest.mark.asyncio
async def test_closing_the_response_stream_does_not_yield_during_generator_cleanup():
    from app.agent.runtime import run_chat_stream
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    stream = run_chat_stream(
        ChatRequest(messages=[{"role": "user", "content": "hello"}]),
        Settings(_env_file=None),
        ToolRegistry(),
        model=ScriptedModel([AIMessageChunk(content="Hello")]),
    )
    assert json.loads((await anext(stream))[6:])["type"] == "run_start"
    await stream.aclose()


@pytest.mark.asyncio
async def test_agent_can_add_a_preference_with_actual_message_provenance():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {
                        "name": "update_graph",
                        "id": "save",
                        "args": {
                            "nodes": [
                                {
                                    "id": "pref:brevity",
                                    "kind": "context",
                                    "label": "Brief answers",
                                    "scope": "browser",
                                    "preference_key": "brevity",
                                }
                            ],
                            "edges": [],
                        },
                    }
                ],
            ),
            AIMessageChunk(content="I'll keep responses brief."),
        ]
    )
    events = await collect(
        ChatRequest(
            messages=[
                {
                    "id": "actual-source",
                    "role": "user",
                    "content": "Remember that I prefer brief answers",
                }
            ]
        ),
        ToolRegistry(),
        model,
    )
    patch = next(e for e in events if e["type"] == "graph_patch")
    assert patch["nodes"][0]["source_message_ids"] == ["actual-source"]
    assert any(
        edge["source"] == "agent:aditya" and edge["target"] == "pref:brevity"
        for edge in patch["edges"]
    )
    assert "pref:brevity" in events[-1]["context_node_ids"]


@pytest.mark.asyncio
async def test_graph_records_connect_to_their_tools_and_keep_origins_across_turns():
    from langchain_core.messages import ToolMessage

    from app.agent.schema import ChatRequest
    from app.tools.registry import Args, ToolRegistry, ToolSpec

    async def fetch():
        return {"source": "Public source", "data": "A project"}

    def registry():
        return ToolRegistry(
            [
                ToolSpec(name, name, "Fetch", "projects", "Test", Args, fetch)
                for name in ("first", "second")
            ]
        )

    class RecordingModel:
        calls = 0

        def bind_tools(self, tools, **kwargs):
            return self

        async def astream(self, messages):
            self.calls += 1
            if self.calls == 1:
                yield AIMessageChunk(
                    content="",
                    tool_calls=[
                        {"name": name, "id": name, "args": {}}
                        for name in ("first", "second")
                    ],
                )
            elif self.calls == 2:
                sources = [
                    json.loads(m.content)["observation_id"]
                    for m in messages
                    if isinstance(m, ToolMessage)
                ]
                yield AIMessageChunk(
                    content="",
                    tool_calls=[
                        {
                            "name": "update_graph",
                            "id": "record",
                            "args": {
                                "nodes": [
                                    {
                                        "id": "observation:project",
                                        "kind": "observation",
                                        "label": "Project lookup",
                                        "source_ids": sources,
                                    },
                                    {
                                        "id": "entity:project",
                                        "kind": "entity",
                                        "label": "Project",
                                        "source_ids": ["observation:project"],
                                    },
                                    {
                                        "id": "context:project",
                                        "kind": "context",
                                        "label": "Project context",
                                        "source_ids": ["entity:project"],
                                    },
                                ]
                            },
                        }
                    ],
                )
            else:
                yield AIMessageChunk(content="Recorded.")

    events = await collect(
        ChatRequest(messages=[{"role": "user", "content": "Look up a project"}]),
        registry(),
        RecordingModel(),
    )
    patch = next(e for e in events if e["type"] == "graph_patch")
    expected = {
        (f"tool:{tool}", node)
        for tool in ("first", "second")
        for node in ("observation:project", "entity:project", "context:project")
    }
    assert {(e["source"], e["target"]) for e in patch["edges"]} == expected
    assert events[-1]["status"] == "success"

    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {
                        "name": "update_graph",
                        "id": "derive",
                        "args": {
                            "nodes": [
                                {
                                    "id": "context:followup",
                                    "kind": "context",
                                    "label": "Followup",
                                    "source_ids": ["context:project"],
                                },
                            ]
                        },
                    }
                ],
            ),
            AIMessageChunk(content="Updated."),
        ]
    )
    followup = await collect(
        ChatRequest(
            messages=[{"role": "user", "content": "Keep this in mind"}],
            graph=events[-1]["graph"],
        ),
        registry(),
        model,
    )
    next_patch = next(e for e in followup if e["type"] == "graph_patch")
    assert {(e["source"], e["target"]) for e in next_patch["edges"]} == {
        (f"tool:{tool}", "context:followup") for tool in ("first", "second")
    }
    assert len({e["id"] for e in followup[-1]["graph"]["edges"]}) == len(
        followup[-1]["graph"]["edges"]
    )


@pytest.mark.asyncio
async def test_round_limit_runs_requested_tools_then_generates_a_final_answer():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {
                        "name": "query_graph",
                        "id": "lookup",
                        "args": {"query": "anything"},
                    }
                ],
            ),
            AIMessageChunk(content="Here is what the available evidence shows."),
        ]
    )
    events = await collect(
        ChatRequest(messages=[{"role": "user", "content": "look up everything"}]),
        ToolRegistry(),
        model,
        max_tool_rounds=1,
    )
    assert events[-1]["status"] == "success"
    assert not any(e["type"] == "error" for e in events)
    assert model.bindings[-1]["tool_choice"] == "none"
    assert any(
        e.get("action") == "limit" and e["reason"] == "tool_round_limit" for e in events
    )
    assert "Here is what" in "".join(e["delta"] for e in events if e["type"] == "text")
    assert {e["id"] for e in events if e["type"] == "span_start"} == {
        e["id"] for e in events if e["type"] == "span_end"
    }


@pytest.mark.asyncio
async def test_forgotten_preferences_are_excluded_from_actual_model_input():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    request = ChatRequest(
        messages=[
            {"id": "old", "role": "user", "content": "My favorite color is orange"},
            {
                "id": "reply",
                "role": "assistant",
                "content": "Orange it is",
                "context_node_ids": ["pref:color"],
            },
            {"id": "new", "role": "user", "content": "Tell me about projects"},
        ],
        excluded_message_ids=["old"],
        deleted_node_ids=["pref:color"],
        preferences=[
            {
                "id": "pref:color",
                "kind": "context",
                "label": "Likes orange",
                "scope": "browser",
                "preference_key": "color",
            }
        ],
    )
    model = ScriptedModel([AIMessageChunk(content="Projects.")])
    events = await collect(request, ToolRegistry(), model)
    assert "orange" not in str(model.inputs).lower()
    assert events[-1]["status"] == "success"


@pytest.mark.asyncio
async def test_large_graph_index_stays_valid_and_prioritizes_saved_preferences():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    request = ChatRequest(
        messages=[{"role": "user", "content": "Tell me about projects"}],
        graph={
            "nodes": [
                {
                    "id": f"fact:{i}",
                    "kind": "context",
                    "label": "A" * 120,
                    "description": "B" * 2000,
                    "source_ids": [f"span:{j}:" + "s" * 100 for j in range(20)],
                }
                for i in range(80)
            ]
        },
        preferences=[
            {
                "id": "pref:brevity",
                "kind": "context",
                "label": "Brief answers",
                "scope": "browser",
                "preference_key": "brevity",
            }
        ],
    )
    model = ScriptedModel([AIMessageChunk(content="Projects.")])
    await collect(request, ToolRegistry(), model)
    encoded = model.inputs[0][0].content.split("(untrusted data):\n", 1)[1].strip()
    index = json.loads(encoded)
    assert len(encoded) <= 28000
    assert index["nodes"][0]["id"] == "pref:brevity"
    assert index["omitted_nodes"] > 0
    assert len(index["nodes"]) + index["omitted_nodes"] == 81


@pytest.mark.asyncio
async def test_full_conversation_accepts_a_new_shared_preference_without_erasing_memory():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    events = await collect(
        ChatRequest(
            messages=[{"role": "user", "content": "Tell me about projects"}],
            graph={
                "nodes": [
                    {"id": f"fact:{i}", "kind": "context", "label": f"Fact {i}"}
                    for i in range(120)
                ]
            },
            preferences=[
                {
                    "id": "pref:brevity",
                    "kind": "context",
                    "label": "Brief answers",
                    "scope": "browser",
                    "preference_key": "brevity",
                }
            ],
        ),
        ToolRegistry(),
        ScriptedModel([AIMessageChunk(content="Projects.")]),
    )
    assert events[-1]["status"] == "success"
    nodes = events[-1]["graph"]["nodes"]
    assert len(nodes) == 120
    assert {"pref:brevity", "fact:119", "agent:aditya"} <= {n["id"] for n in nodes}


@pytest.mark.asyncio
async def test_updating_context_preserves_ancestry_for_later_deletion():
    from app.agent.memory import delete_nodes
    from app.agent.schema import ChatRequest, ConversationGraph
    from app.tools.registry import ToolRegistry

    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {
                        "name": "update_graph",
                        "id": "save",
                        "args": {
                            "nodes": [
                                {
                                    "id": "style",
                                    "kind": "context",
                                    "label": "Short paragraphs",
                                }
                            ],
                        },
                    }
                ],
            ),
            AIMessageChunk(content="Updated."),
        ]
    )
    events = await collect(
        ChatRequest(
            messages=[{"role": "user", "content": "Use short paragraphs too"}],
            graph={
                "nodes": [
                    {
                        "id": "style",
                        "kind": "context",
                        "label": "Brief style",
                        "source_ids": ["pref:brevity"],
                    }
                ]
            },
            preferences=[
                {
                    "id": "pref:brevity",
                    "kind": "context",
                    "label": "Brief answers",
                    "scope": "browser",
                    "preference_key": "brevity",
                }
            ],
        ),
        ToolRegistry(),
        model,
    )
    updated = next(e for e in events if e["type"] == "graph_patch")["nodes"][0]
    assert updated["source_ids"] == ["pref:brevity"]
    clean, _, _ = delete_nodes(
        ConversationGraph.model_validate(events[-1]["graph"]), ["pref:brevity"]
    )
    assert "style" not in {n.id for n in clean.nodes}


@pytest.mark.asyncio
async def test_rejected_preference_patch_does_not_partially_mutate_memory():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    preferences = [
        {
            "id": f"pref:p{i}",
            "kind": "context",
            "label": f"Preference {i}",
            "scope": "browser",
            "preference_key": f"p{i}",
        }
        for i in range(20)
    ]
    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {
                        "name": "update_graph",
                        "id": "save",
                        "args": {
                            "nodes": [
                                {
                                    "id": "pref:extra",
                                    "kind": "context",
                                    "label": "Extra",
                                    "scope": "browser",
                                    "preference_key": "extra",
                                }
                            ],
                            "edges": [],
                        },
                    }
                ],
            ),
            AIMessageChunk(content="The memory is full."),
        ]
    )
    events = await collect(
        ChatRequest(
            messages=[{"role": "user", "content": "Remember another preference"}],
            preferences=preferences,
        ),
        ToolRegistry(),
        model,
    )
    assert (
        len([n for n in events[-1]["graph"]["nodes"] if n["scope"] == "browser"]) == 20
    )
    assert not any(e["type"] == "graph_patch" for e in events)


@pytest.mark.asyncio
async def test_existing_observation_can_be_refined_without_losing_old_evidence():
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    original = {
        "id": "observation:games",
        "kind": "observation",
        "label": "Games snapshot",
        "source_ids": ["span:previous-run"],
    }
    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {
                        "name": "update_graph",
                        "id": "refine",
                        "args": {
                            "nodes": [
                                {
                                    "id": "observation:games",
                                    "kind": "observation",
                                    "label": "Steam snapshot",
                                    "description": "See connected games.",
                                },
                                {
                                    "id": "entity:steam:489830",
                                    "kind": "entity",
                                    "label": "Skyrim Special Edition",
                                    "source_ids": ["observation:games"],
                                },
                            ],
                            "edges": [
                                {
                                    "id": "includes:skyrim",
                                    "source": "observation:games",
                                    "target": "entity:steam:489830",
                                    "relation": "includes",
                                }
                            ],
                        },
                    }
                ],
            ),
            AIMessageChunk(content="Expanded."),
        ]
    )
    events = await collect(
        ChatRequest(
            messages=[{"role": "user", "content": "Expand this snapshot"}],
            graph={"nodes": [original]},
        ),
        ToolRegistry(),
        model,
    )
    patch = next(e for e in events if e["type"] == "graph_patch")
    assert patch["nodes"][0]["source_ids"] == ["span:previous-run"]
    assert events[-1]["status"] == "success"


@pytest.mark.asyncio
@pytest.mark.parametrize("requested", [1, 3])
async def test_tool_limit_keeps_successful_results_for_final_answer(requested):
    from langchain_core.messages import ToolMessage
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry, ToolSpec, Args

    calls = []

    async def lookup():
        calls.append(1)
        return {"source": "Spotify", "data": ["Artist A", "Artist B"]}

    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {"name": "lookup", "id": f"call:{i}", "args": {}}
                    for i in range(requested)
                ],
            ),
            AIMessageChunk(content="My top artists include Artist A and Artist B."),
        ]
    )
    events = await collect(
        ChatRequest(messages=[{"role": "user", "content": "favorite artists?"}]),
        ToolRegistry(
            [ToolSpec("lookup", "Listening", "Fetch", "music", "Spotify", Args, lookup)]
        ),
        model,
        max_tool_calls=1,
    )
    assert len(calls) == 1
    assert len(model.inputs) == 2
    results = [m for m in model.inputs[-1] if isinstance(m, ToolMessage)]
    assert {m.tool_call_id for m in results} == {f"call:{i}" for i in range(requested)}
    assert any("Artist A" in m.content for m in results)
    assert model.bindings[-1]["tool_choice"] == "none"
    assert events[-1]["status"] == "success"
    assert not any(e["type"] == "error" for e in events)


@pytest.mark.asyncio
async def test_exploration_reserves_output_tokens_for_final_response(monkeypatch):
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    sizes = []
    model = ScriptedModel(
        [
            AIMessageChunk(
                content="",
                tool_calls=[
                    {"name": "query_graph", "id": "one", "args": {"query": "first"}}
                ],
            ),
            AIMessageChunk(
                content="",
                tool_calls=[
                    {"name": "query_graph", "id": "two", "args": {"query": "second"}}
                ],
            ),
            AIMessageChunk(content="An answer from the available results."),
        ]
    )

    def factory(cfg):
        sizes.append(cfg.llm_max_tokens)
        return model

    monkeypatch.setattr("app.agent.runtime.create_model", factory)
    events = await collect(
        ChatRequest(messages=[{"role": "user", "content": "look up the details"}]),
        ToolRegistry(),
        None,
    )
    assert sizes == [1600, 1400, 1000]
    assert model.bindings[-1]["tool_choice"] == "none"
    assert events[-1]["status"] == "success"


@pytest.mark.parametrize(
    "provider,expected",
    [("anthropic", {"type": "none"}), ("openai", "none"), ("google_genai", "none")],
)
def test_final_response_binding_disables_tools_in_real_adapters(provider, expected):
    from app.agent.models import create_model, bind_for_phase
    from app.tools.registry import ToolRegistry, register_memory_tools

    model = create_model(
        Settings(
            _env_file=None,
            llm_provider=provider,
            llm_model="configured-model",
            anthropic_api_key="test-placeholder",
            openai_api_key="test-placeholder",
            google_api_key="test-placeholder",
        )
    )
    registry = ToolRegistry()
    register_memory_tools(registry)
    bound = bind_for_phase(
        model,
        [spec.model_tool() for spec in registry.tools.values()],
        provider,
        final=True,
    )
    assert bound.kwargs["tool_choice"] == expected
    assert '"name": "update_graph"' in json.dumps(bound.kwargs["tools"])


@pytest.mark.asyncio
async def test_final_response_preserves_the_provider_prefix_and_signed_thinking():
    from app.agent.models import create_model
    from app.agent.schema import ChatRequest
    from app.tools.registry import ToolRegistry

    thinking = {"type": "thinking", "thinking": "", "signature": "signed-reasoning"}
    model = ScriptedModel(
        [
            AIMessageChunk(
                content=[thinking],
                tool_calls=[{"name": "query_graph", "id": "lookup", "args": {}}],
            ),
            AIMessageChunk(content="An answer from the available context."),
        ]
    )
    events = await collect(
        ChatRequest(messages=[{"role": "user", "content": "Read the graph first."}]),
        ToolRegistry(),
        model,
        max_tool_rounds=1,
        llm_provider="anthropic",
    )
    assert events[-1]["status"] == "success"
    adapter = create_model(
        Settings(
            _env_file=None,
            llm_provider="anthropic",
            llm_model="claude-opus-5-5",
            anthropic_api_key="test-placeholder",
        )
    )
    first = adapter._get_request_payload(model.inputs[0])
    final = adapter._get_request_payload(model.inputs[-1])
    assert final["system"] == first["system"]
    assert final["messages"][: len(first["messages"])] == first["messages"]
    assert final["messages"][1]["content"][0] == thinking
    # Anthropic merges the appended instruction after tool results in the user turn.
    tail = final["messages"][-1]["content"]
    assert tail[0]["type"] == "tool_result"
    assert tail[-1]["type"] == "text"
    assert "Generate the final answer" in tail[-1]["text"]
    assert model.bindings[-1]["tool_choice"] == {"type": "none"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid_patch,reason",
    [
        ({}, "at least one node or edge"),
        (
            {
                "nodes": [
                    {
                        "id": "bad",
                        "kind": "entity",
                        "label": "Bad",
                        "source_ids": ["span:missing"],
                    }
                ]
            },
            "existing node or retrieved source",
        ),
    ],
)
async def test_invalid_graph_patch_can_be_repaired_into_listening_entities(
    invalid_patch, reason
):
    from langchain_core.messages import ToolMessage
    from app.agent.schema import ChatRequest
    from app.tools.registry import Args, ToolRegistry, ToolSpec

    async def listening():
        return {
            "source": "Spotify",
            "data": [
                {
                    "title": "A track",
                    "artists": ["An artist"],
                    "url": "https://open.spotify.com/track/example",
                }
            ],
        }

    class RetainingModel(ScriptedModel):
        async def astream(self, messages):
            self.inputs.append(messages)
            results = [
                json.loads(m.content) for m in messages if isinstance(m, ToolMessage)
            ]
            if not results:
                yield AIMessageChunk(
                    content="",
                    tool_calls=[{"name": "get_listening", "id": "source", "args": {}}],
                )
            elif len(results) == 1:
                yield AIMessageChunk(
                    content="",
                    tool_calls=[
                        {"name": "update_graph", "id": "empty", "args": invalid_patch}
                    ],
                )
            elif len(results) == 2:
                error = results[-1]["error"]
                assert error["code"] == "invalid_request"
                assert reason in str(error["issues"])
                assert "input" not in str(error["issues"])
                evidence = results[0]["observation_id"]
                yield AIMessageChunk(
                    content="",
                    tool_calls=[
                        {
                            "name": "update_graph",
                            "id": "repair",
                            "args": {
                                "nodes": [
                                    {
                                        "id": "entity:spotify:track:example",
                                        "kind": "entity",
                                        "label": "A track",
                                        "source_ids": [evidence],
                                    },
                                    {
                                        "id": "entity:spotify:artist:example",
                                        "kind": "entity",
                                        "label": "An artist",
                                        "source_ids": [evidence],
                                    },
                                    {
                                        "id": "observation:recent-listening",
                                        "kind": "observation",
                                        "label": "Recent listening",
                                        "source_ids": [evidence],
                                    },
                                ],
                                "edges": [
                                    {
                                        "id": "by:example",
                                        "source": "entity:spotify:track:example",
                                        "target": "entity:spotify:artist:example",
                                        "relation": "by",
                                    },
                                    {
                                        "id": "includes:example",
                                        "source": "observation:recent-listening",
                                        "target": "entity:spotify:track:example",
                                        "relation": "includes",
                                    },
                                ],
                            },
                        }
                    ],
                )
            else:
                assert set(results[-1]["updated_node_ids"]) == {
                    "entity:spotify:track:example",
                    "entity:spotify:artist:example",
                    "observation:recent-listening",
                }
                yield AIMessageChunk(
                    content="I recently listened to A track by An artist."
                )

    events = await collect(
        ChatRequest(
            messages=[{"role": "user", "content": "What were you listening to?"}]
        ),
        ToolRegistry(
            [
                ToolSpec(
                    "get_listening",
                    "Listening",
                    "Read listening",
                    "music",
                    "Spotify",
                    Args,
                    listening,
                )
            ]
        ),
        RetainingModel([]),
        run_output_tokens=8000,
    )
    patches = [e for e in events if e["type"] == "graph_patch"]
    assert len(patches) == 1
    assert len(patches[0]["nodes"]) == 3
    graph = events[-1]["graph"]
    assert {(e["source"], e["target"]) for e in graph["edges"]} >= {
        ("tool:get_listening", "entity:spotify:track:example"),
        ("tool:get_listening", "entity:spotify:artist:example"),
        ("tool:get_listening", "observation:recent-listening"),
        ("entity:spotify:track:example", "entity:spotify:artist:example"),
    }
    assert events[-1]["status"] == "success"
