"""Graph operations shared by tools and request preparation; no embeddings."""

import json
import re
from datetime import datetime, timezone
from hashlib import sha256

from app.agent.schema import (
    ChatMessage,
    ConversationGraph,
    GraphEdge,
    GraphNode,
    GraphPatch,
)


class GraphUpdateError(ValueError):
    """A graph rule violation whose message is safe to return for agent repair."""


def memory_index(graph: ConversationGraph, max_chars: int = 28000) -> str:
    """Send whole index entries; query_graph retains the complete node details."""
    dynamic = sorted(
        (n for n in reversed(graph.nodes) if n.scope != "application"),
        key=lambda n: n.scope != "browser",
    )
    entries = []
    for node in dynamic:
        entry = {
            "id": node.id,
            "kind": node.kind,
            "label": node.label,
            "description": node.description[:300],
            "scope": node.scope,
        }
        candidate = {
            "nodes": [*entries, entry],
            "omitted_nodes": len(dynamic) - len(entries) - 1,
        }
        if len(json.dumps(candidate, ensure_ascii=False)) <= max_chars:
            entries.append(entry)
    return json.dumps(
        {"nodes": entries, "omitted_nodes": len(dynamic) - len(entries)},
        ensure_ascii=False,
    )


def _deletion_provenance(nodes: list[GraphNode], ids: list[str]):
    deleted = set(ids)
    # Derived context/observations must be forgotten along with their evidence.
    changed = True
    while changed:
        changed = False
        for node in nodes:
            if node.id in deleted and node.kind == "observation":
                evidence = {sid for sid in node.source_ids if sid.startswith("span:")}
                if evidence - deleted:
                    deleted.update(evidence)
                    changed = True
        for node in nodes:
            if (
                node.kind not in {"agent", "tool"}
                and node.id not in deleted
                and deleted.intersection(node.source_ids)
            ):
                deleted.add(node.id)
                changed = True
    excluded = {mid for n in nodes if n.id in deleted for mid in n.source_message_ids}
    return deleted, excluded


def delete_nodes(
    graph: ConversationGraph, ids: list[str]
) -> tuple[ConversationGraph, list[str], list[str]]:
    deleted, excluded = _deletion_provenance(graph.nodes, ids)
    nodes = [
        n for n in graph.nodes if n.kind in {"agent", "tool"} or n.id not in deleted
    ]
    retained = {n.id for n in nodes}
    edges = [e for e in graph.edges if e.source in retained and e.target in retained]
    return (
        ConversationGraph(nodes=nodes, edges=edges),
        sorted(deleted),
        sorted(excluded),
    )


def reconcile_graph(
    graph: ConversationGraph,
    topology: ConversationGraph,
    deleted_ids: list[str],
    preferences: list[GraphNode] | None = None,
) -> tuple[ConversationGraph, list[str], list[str]]:
    """Fit canonical preferences before recent conversation memory and rebuild topology."""
    structural = {n.id: n for n in topology.nodes}
    dynamic = {
        n.id: n
        for n in graph.nodes
        if n.scope != "application"
        and n.id not in structural
        and (preferences is None or n.scope != "browser")
    }
    if preferences is not None:
        dynamic.update((n.id, n) for n in preferences if n.id not in structural)
    candidates = list(dynamic.values())
    now = datetime.now(timezone.utc)
    expired = [
        n.id
        for n in candidates
        if n.expires_at
        and n.expires_at.replace(tzinfo=n.expires_at.tzinfo or timezone.utc) <= now
    ]
    deleted, excluded = _deletion_provenance(candidates, [*deleted_ids, *expired])
    prioritized = sorted(
        (n for n in reversed(candidates) if n.id not in deleted),
        key=lambda n: n.scope != "browser",
    )
    retained = {n.id for n in prioritized[: max(0, 120 - len(structural))]}
    nodes = {**structural, **{n.id: n for n in candidates if n.id in retained}}
    edges = {e.id: e for e in topology.edges}
    for edge in reversed(graph.edges):
        if len(edges) >= 240:
            break
        if (
            edge.source in nodes
            and edge.target in nodes
            and edge.id not in edges
            and not (
                nodes[edge.source].scope == "application"
                and nodes[edge.target].scope == "application"
            )
        ):
            edges[edge.id] = edge
    return (
        ConversationGraph(nodes=list(nodes.values()), edges=list(edges.values())),
        sorted(deleted),
        sorted(excluded),
    )


def sanitize_graph(
    graph: ConversationGraph, topology: ConversationGraph, deleted_ids: list[str]
) -> ConversationGraph:
    return reconcile_graph(graph, topology, deleted_ids)[0]


def apply_patch(
    graph: ConversationGraph, patch: GraphPatch, deleted_ids: list[str] | None = None
) -> ConversationGraph:
    nodes = {n.id: n for n in graph.nodes}
    protected = {n.id for n in graph.nodes if n.kind in {"agent", "tool"}}
    deleted = set(deleted_ids or [])
    for node in patch.nodes:
        if node.kind in {"agent", "tool"} or node.id in protected:
            raise GraphUpdateError("Application topology cannot be edited")
        if node.id in deleted or deleted.intersection(node.source_ids):
            raise GraphUpdateError("A deleted memory cannot be restored")
        old = nodes.get(node.id)
        if old:
            # Upserts retain the ancestry needed for a later forget operation.
            node = GraphNode.model_validate(
                {
                    **node.model_dump(),
                    "source_ids": list(
                        dict.fromkeys([*old.source_ids, *node.source_ids])
                    ),
                    "source_message_ids": list(
                        dict.fromkeys(
                            [
                                *old.source_message_ids,
                                *node.source_message_ids,
                            ]
                        )
                    )[-40:],
                }
            )
        nodes[node.id] = node
    edges = {e.id: e for e in graph.edges}
    for edge in patch.edges:
        if edge.source in protected and edge.target in protected:
            raise GraphUpdateError("Application topology edges cannot be edited")
        edges[edge.id] = edge
    return ConversationGraph(nodes=list(nodes.values()), edges=list(edges.values()))


def prepare_messages(
    messages: list[ChatMessage],
    deleted_ids: list[str],
    excluded_ids: list[str],
    max_chars: int = 24000,
) -> list[dict]:
    deleted, excluded = set(deleted_ids), set(excluded_ids)
    usable = [
        m
        for m in messages
        if m.id not in excluded and not deleted.intersection(m.context_node_ids)
    ]
    selected, remaining = [], max_chars
    for message in reversed(usable):
        if len(message.content) > remaining:
            break
        selected.append({"role": message.role, "content": message.content})
        remaining -= len(message.content)
    return list(reversed(selected))


def connect_record_origins(
    graph: ConversationGraph, node_ids: list[str], source_nodes: dict[str, str]
) -> tuple[ConversationGraph, list[GraphEdge]]:
    """Keep visible producer links independently of ephemeral waterfall spans."""
    nodes = {node.id: node for node in graph.nodes}
    structural = {node.id for node in graph.nodes if node.scope == "application"}
    incoming: dict[str, set[str]] = {}
    for edge in graph.edges:
        if edge.source in structural and edge.target not in structural:
            incoming.setdefault(edge.target, set()).add(edge.source)

    def origins(node_id: str) -> set[str]:
        pending, visited, result = [node_id], set(), set()
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            if current in source_nodes:
                result.update({source_nodes[current]} & structural)
            elif current in structural:
                result.add(current)
            elif current in nodes:
                result.update(incoming.get(current, set()))
                pending.extend(nodes[current].source_ids)
        return result

    pairs = {(edge.source, edge.target) for edge in graph.edges}
    added = []
    for node_id in node_ids:
        producers = origins(node_id) or {"agent:aditya"}
        for producer in sorted(producers & structural):
            if (producer, node_id) in pairs:
                continue
            digest = sha256(f"{producer}\0{node_id}".encode()).hexdigest()[:24]
            added.append(
                GraphEdge(
                    id=f"produced:{digest}",
                    source=producer,
                    target=node_id,
                    relation="produced",
                )
            )
            pairs.add((producer, node_id))
    return ConversationGraph(nodes=graph.nodes, edges=[*graph.edges, *added]), added


def query_graph(graph: ConversationGraph, query: str, limit: int = 8) -> dict:
    terms = set(re.findall(r"[\w]+", query.lower()))
    scored = []
    for node in graph.nodes:
        if node.kind in {"agent", "tool"}:
            continue
        words = set(re.findall(r"[\w]+", f"{node.label} {node.description}".lower()))
        score = len(terms & words)
        if query.strip() == node.id:
            score += 100
        if score:
            scored.append((score, node.id))
    ids = {nid for _, nid in sorted(scored, reverse=True)[:limit]}
    for edge in graph.edges:
        if len(ids) >= limit:
            break
        if edge.source in ids:
            ids.add(edge.target)
        elif edge.target in ids:
            ids.add(edge.source)
    return {
        "nodes": [n.model_dump(mode="json") for n in graph.nodes if n.id in ids],
        "edges": [
            e.model_dump() for e in graph.edges if e.source in ids and e.target in ids
        ],
    }
