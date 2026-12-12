export type NodeKind = "agent" | "tool" | "observation" | "context" | "entity";
export type Domain = "general" | "career" | "projects" | "music" | "watching" | "gaming" | "web" | "memory";
export interface GraphNode {
  id: string; kind: NodeKind; label: string; description?: string;
  domain?: Domain; provider?: string; available?: boolean;
  scope: "application" | "conversation" | "browser";
  preference_key?: string | null; source_ids?: string[]; source_message_ids?: string[];
  url?: string | null; observed_at?: string | null; expires_at?: string | null;
}
export interface GraphEdge { id: string; source: string; target: string; relation: string }
export interface ConversationGraph { nodes: GraphNode[]; edges: GraphEdge[] }
export interface Message {
  id: string; role: "user" | "assistant"; content: string;
  context_node_ids: string[]; excluded?: boolean;
}
export interface Conversation {
  id: string; title: string; updated_at: string; messages: Message[];
  graph: ConversationGraph; deleted_node_ids: string[]; excluded_message_ids: string[];
}
export interface BrowserState {
  version: 1; reset_at: number; active_id: string; conversations: Conversation[]; preferences: GraphNode[];
  deleted_preference_ids: string[]; excluded_message_ids: string[];
}
export interface Span {
  id: string; run_id?: string; name: string; kind: "model" | "tool";
  node_id: string; edge_id?: string | null; parent_id?: string;
  start_ms: number; end_ms?: number; duration_ms?: number;
  status: "running" | "success" | "error" | "cancelled";
  input?: unknown; output?: unknown; cache_status?: string | null; node_ids?: string[];
  usage?: { input_tokens?: number; output_tokens?: number } | null;
}
export interface TraceRun { id: string; spans: Span[]; status: string; duration_ms?: number; started_at?: number }
export type AgentEvent =
  | { type: "run_start"; run_id: string; graph: ConversationGraph }
  | ({ type: "span_start" } & Omit<Span, "status">)
  | { type: "span_end"; id: string; end_ms: number; duration_ms: number; status: Span["status"]; output?: unknown; cache_status?: string; node_ids?: string[]; usage?: Span["usage"] }
  | { type: "text"; delta: string }
  | { type: "graph_patch"; nodes: GraphNode[]; edges: GraphEdge[] }
  | { type: "error"; message: string }
  | { type: "done"; run_id: string; status: string; duration_ms: number; graph: ConversationGraph; context_node_ids: string[] };

export const DOMAIN_COLORS: Record<Domain, string> = {
  general: "#ef4444", career: "#eab86f", projects: "#77a8e8", music: "#7bbf8c",
  watching: "#c08ddc", gaming: "#65c4c9", web: "#dc9b77", memory: "#b1a0e1",
};
export const apiUrl = (path: string) => `${(process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "")}/api/${path}`;
export const emptyGraph = (): ConversationGraph => ({ nodes: [], edges: [] });
