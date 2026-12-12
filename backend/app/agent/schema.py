from datetime import datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

Identifier = Annotated[
    str, Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9:_-]+$")
]
Domain = Literal[
    "general", "career", "projects", "music", "watching", "gaming", "web", "memory"
]


class GraphNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    kind: Literal["agent", "tool", "observation", "context", "entity"]
    label: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    domain: Domain = "general"
    provider: str = Field(default="", max_length=60)
    available: bool = True
    scope: Literal["application", "conversation", "browser"] = "conversation"
    preference_key: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,60}$")
    source_ids: list[Identifier] = Field(default_factory=list, max_length=20)
    source_message_ids: list[Identifier] = Field(default_factory=list, max_length=40)
    url: str | None = Field(default=None, max_length=2048, pattern=r"^https?://")
    observed_at: datetime | None = None
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        structural = self.kind in {"agent", "tool"}
        if structural != (self.scope == "application"):
            raise ValueError("Only agent/tool nodes have application scope")
        if self.scope == "browser" and (
            self.kind != "context" or not self.preference_key
        ):
            raise ValueError("Browser scope requires an explicit visitor preference")
        if self.scope == "browser" and self.id != f"pref:{self.preference_key}":
            raise ValueError("Saved preference ID must be pref:<preference_key>")
        return self


class GraphEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    source: Identifier
    target: Identifier
    relation: str = Field(min_length=1, max_length=60)


class ConversationGraph(BaseModel):
    nodes: list[GraphNode] = Field(default_factory=list, max_length=120)
    edges: list[GraphEdge] = Field(default_factory=list, max_length=240)

    @model_validator(mode="after")
    def consistent(self):
        ids = {n.id for n in self.nodes}
        if len(ids) != len(self.nodes) or len({e.id for e in self.edges}) != len(
            self.edges
        ):
            raise ValueError("Graph IDs must be unique")
        if any(e.source not in ids or e.target not in ids for e in self.edges):
            raise ValueError("Graph edges must reference existing nodes")
        return self


class GraphPatch(BaseModel):
    """A nonempty, bounded set of conversation graph changes."""

    model_config = ConfigDict(extra="forbid")
    nodes: list[GraphNode] = Field(
        default_factory=list,
        max_length=12,
        description="Nodes to create/update. Provide at least one node or edge; empty updates are rejected. Prefer 2-4 compact nodes per call.",
    )
    edges: list[GraphEdge] = Field(
        default_factory=list,
        max_length=24,
        description="Relationships whose endpoints already exist or appear in this patch. Provide at least one node or edge.",
    )

    @model_validator(mode="after")
    def nonempty(self):
        if not self.nodes and not self.edges:
            raise ValueError("A graph update must contain at least one node or edge")
        return self


class ChatMessage(BaseModel):
    id: Identifier = Field(default_factory=lambda: str(uuid4()))
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)
    context_node_ids: list[Identifier] = Field(default_factory=list, max_length=120)

    @model_validator(mode="after")
    def user_length(self):
        if self.role == "user" and len(self.content) > 4000:
            raise ValueError("User messages are limited to 4000 characters")
        return self


class ChatRequest(BaseModel):
    conversation_id: Identifier = "conversation"
    messages: list[ChatMessage] = Field(min_length=1, max_length=60)
    graph: ConversationGraph = Field(default_factory=ConversationGraph)
    preferences: list[GraphNode] = Field(default_factory=list, max_length=20)
    deleted_node_ids: list[Identifier] = Field(default_factory=list, max_length=1000)
    excluded_message_ids: list[Identifier] = Field(
        default_factory=list, max_length=1000
    )

    @model_validator(mode="after")
    def valid_turn(self):
        if self.messages[-1].role != "user":
            raise ValueError("The latest message must be a user message")
        if any(p.kind != "context" or p.scope != "browser" for p in self.preferences):
            raise ValueError("Preferences must be browser-scoped Context nodes")
        return self
