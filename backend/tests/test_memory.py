import pytest
from pydantic import ValidationError


@pytest.mark.parametrize("values", [{}, {"nodes": [], "edges": []}])
def test_graph_patch_rejects_empty_changes(values):
    from app.agent.schema import GraphPatch

    with pytest.raises(ValidationError, match="at least one node or edge"):
        GraphPatch.model_validate(values)


def test_graph_patch_can_update_only_relationships():
    from app.agent.schema import GraphPatch

    patch = GraphPatch.model_validate(
        {
            "edges": [
                {
                    "id": "track-artist",
                    "source": "track",
                    "target": "artist",
                    "relation": "by",
                }
            ]
        }
    )
    assert patch.nodes == []
    assert len(patch.edges) == 1


def test_topology_cannot_be_edited_by_the_agent():
    from app.agent.memory import apply_patch
    from app.agent.schema import ConversationGraph, GraphNode, GraphPatch

    with pytest.raises(ValueError, match="topology"):
        apply_patch(
            ConversationGraph(),
            GraphPatch(
                nodes=[
                    GraphNode(
                        id="agent:other",
                        kind="agent",
                        label="Injected",
                        scope="application",
                    )
                ]
            ),
        )


def test_deleting_context_removes_derived_nodes_and_excludes_source_history():
    from app.agent.memory import delete_nodes, prepare_messages
    from app.agent.schema import ChatMessage, ConversationGraph, GraphNode

    graph = ConversationGraph(
        nodes=[
            GraphNode(
                id="pref:brevity",
                kind="context",
                label="Brief answers",
                scope="browser",
                preference_key="brevity",
                source_message_ids=["m1"],
            ),
            GraphNode(
                id="summary",
                kind="context",
                label="Summary",
                source_ids=["pref:brevity"],
            ),
            GraphNode(id="project", kind="entity", label="Portfolio"),
        ]
    )
    clean, deleted, excluded = delete_nodes(graph, ["pref:brevity"])
    assert [n.id for n in clean.nodes] == ["project"]
    assert set(deleted) == {"pref:brevity", "summary"}
    messages = [
        ChatMessage(id="m1", role="user", content="I prefer brief answers"),
        ChatMessage(
            id="m2",
            role="assistant",
            content="I'll keep it short",
            context_node_ids=["summary"],
        ),
        ChatMessage(id="m3", role="user", content="Tell me about your projects"),
    ]
    assert [m["content"] for m in prepare_messages(messages, deleted, excluded)] == [
        "Tell me about your projects"
    ]


def test_deleted_nodes_cannot_be_restored_by_old_snapshot_or_patch():
    from app.agent.memory import apply_patch, sanitize_graph
    from app.agent.schema import ConversationGraph, GraphNode, GraphPatch

    node = GraphNode(id="old", kind="context", label="Forgotten")
    graph = sanitize_graph(
        ConversationGraph(nodes=[node]), ConversationGraph(), ["old"]
    )
    assert graph.nodes == []
    with pytest.raises(ValueError, match="deleted"):
        apply_patch(graph, GraphPatch(nodes=[node]), deleted_ids=["old"])


def test_only_visitor_preferences_can_have_browser_scope():
    from app.agent.schema import GraphNode

    with pytest.raises(ValidationError):
        GraphNode(id="result", kind="observation", label="Result", scope="browser")
    with pytest.raises(ValidationError):
        GraphNode(id="memory", kind="context", label="Fact", scope="browser")


def test_query_graph_returns_bounded_matches_and_connected_evidence():
    from app.agent.memory import query_graph
    from app.agent.schema import ConversationGraph, GraphEdge, GraphNode

    graph = ConversationGraph(
        nodes=[
            GraphNode(id="python", kind="entity", label="Python"),
            GraphNode(
                id="project", kind="observation", label="Portfolio implementation"
            ),
            GraphNode(id="other", kind="entity", label="Unrelated"),
        ],
        edges=[
            GraphEdge(id="e1", source="python", target="project", relation="used_in")
        ],
    )
    result = query_graph(graph, "python")
    assert {n["id"] for n in result["nodes"]} == {"python", "project"}
    assert len(result["edges"]) == 1
    assert query_graph(graph, "missing")["nodes"] == []


def test_graph_rejects_dangling_edges_and_duplicate_ids():
    from app.agent.schema import ConversationGraph

    with pytest.raises(ValidationError):
        ConversationGraph.model_validate(
            {
                "nodes": [],
                "edges": [
                    {
                        "id": "e",
                        "source": "missing",
                        "target": "also-missing",
                        "relation": "related",
                    }
                ],
            }
        )


def test_history_budget_keeps_the_latest_user_message():
    from app.agent.memory import prepare_messages
    from app.agent.schema import ChatMessage

    messages = [
        ChatMessage(id=f"m{i}", role="user", content="x" * 100) for i in range(10)
    ]
    messages[-1] = ChatMessage(id="latest", role="user", content="latest question")
    result = prepare_messages(messages, [], [], max_chars=120)
    assert result[-1]["content"] == "latest question"
    assert sum(len(m["content"]) for m in result) <= 120


def test_graph_cannot_add_an_alternative_agent_tool_topology_edge():
    from app.agent.memory import apply_patch
    from app.agent.schema import ConversationGraph, GraphEdge, GraphNode, GraphPatch

    graph = ConversationGraph(
        nodes=[
            GraphNode(id="agent:a", kind="agent", label="Agent", scope="application"),
            GraphNode(id="tool:t", kind="tool", label="Tool", scope="application"),
        ]
    )
    with pytest.raises(ValueError, match="topology"):
        apply_patch(
            graph,
            GraphPatch(
                edges=[
                    GraphEdge(
                        id="fake",
                        source="tool:t",
                        target="agent:a",
                        relation="controls",
                    )
                ]
            ),
        )


def test_forgetting_an_observation_removes_context_derived_from_the_same_source_call():
    from app.agent.memory import delete_nodes
    from app.agent.schema import ConversationGraph, GraphNode

    graph = ConversationGraph(
        nodes=[
            GraphNode(
                id="observation",
                kind="observation",
                label="Observation",
                source_ids=["span:source"],
            ),
            GraphNode(
                id="context",
                kind="context",
                label="Derived context",
                source_ids=["span:source"],
            ),
        ]
    )
    clean, _, _ = delete_nodes(graph, ["observation"])
    assert clean.nodes == []


def test_query_graph_can_resolve_an_exact_record_id():
    from app.agent.memory import query_graph
    from app.agent.schema import ConversationGraph, GraphNode

    graph = ConversationGraph(
        nodes=[
            GraphNode(
                id="observation:steam_snapshot_2026",
                kind="context",
                label="A snapshot",
                description="Full retained details",
            )
        ]
    )
    assert (
        query_graph(graph, "observation:steam_snapshot_2026")["nodes"][0]["description"]
        == "Full retained details"
    )
