import type { BrowserState, Conversation, ConversationGraph, GraphNode, Message } from "./agent.ts";

export const STORAGE_KEY = "aditya-conversations-v1";
const identifier = /^[a-zA-Z0-9:_-]{1,120}$/;
const unique = (values: string[]) => [...new Set(values)].slice(-1000);

export function newConversation(preferences: GraphNode[] = []): Conversation {
  return { id: crypto.randomUUID(), title: "New conversation", updated_at: new Date().toISOString(),
    messages: [], graph: { nodes: [...preferences], edges: [] }, deleted_node_ids: [], excluded_message_ids: [] };
}

export function startNewConversation(state: BrowserState): BrowserState {
  const current = state.conversations.find(c => c.id === state.active_id);
  if (current && !current.messages.length) return state;
  const empty = state.conversations.find(c => !c.messages.length);
  if (empty) return { ...state, active_id: empty.id };
  const next = newConversation(state.preferences);
  return { ...state, active_id: next.id, conversations: [...state.conversations, next].slice(-12) };
}

export function emptyState(): BrowserState {
  const conversation = newConversation();
  return { version: 1, reset_at: 0, active_id: conversation.id, conversations: [conversation], preferences: [],
    deleted_preference_ids: [], excluded_message_ids: [] };
}

export function clearBrowserState(state: BrowserState): BrowserState {
  return { ...emptyState(), reset_at: Math.max(Date.now(), state.reset_at + 1) };
}

function fitGraph(graph: ConversationGraph): ConversationGraph {
  const prioritized = [...graph.nodes].reverse().sort((a, b) =>
    ["application", "browser", "conversation"].indexOf(a.scope) - ["application", "browser", "conversation"].indexOf(b.scope));
  const ids = new Set(prioritized.slice(0, 120).map(n => n.id));
  return { nodes: graph.nodes.filter(n => ids.has(n.id)),
    edges: graph.edges.filter(e => ids.has(e.source) && ids.has(e.target)).slice(-240) };
}

function prune(graph: ConversationGraph, initial: string[]) {
  const deleted = new Set(initial);
  let changed = true;
  while (changed) {
    changed = false;
    for (const node of graph.nodes) {
      if (node.kind === "observation" && deleted.has(node.id)) for (const id of node.source_ids ?? []) {
        if (id.startsWith("span:") && !deleted.has(id)) { deleted.add(id); changed = true; }
      }
    }
    for (const node of graph.nodes) {
      if (node.scope !== "application" && !deleted.has(node.id) && node.source_ids?.some(id => deleted.has(id))) {
        deleted.add(node.id); changed = true;
      }
    }
  }
  const excluded = graph.nodes.filter(n => deleted.has(n.id)).flatMap(n => n.source_message_ids ?? []);
  const nodes = graph.nodes.filter(n => n.scope === "application" || !deleted.has(n.id));
  const ids = new Set(nodes.map(n => n.id));
  return { graph: { nodes, edges: graph.edges.filter(e => ids.has(e.source) && ids.has(e.target)) },
    deleted: [...deleted], excluded };
}

function excludeMessages(messages: Message[], deleted: string[], excluded: string[]) {
  return messages.map(m => ({ ...m, excluded: m.excluded || excluded.includes(m.id) || m.context_node_ids.some(id => deleted.includes(id)) }));
}

export function forgetNode(state: BrowserState, conversationId: string, nodeId: string): BrowserState {
  const current = state.conversations.find(c => c.id === conversationId);
  const node = current?.graph.nodes.find(n => n.id === nodeId) ?? state.preferences.find(n => n.id === nodeId);
  if (!node || node.scope === "application") return state;
  const savedIds = new Set(state.preferences.map(p => p.id));
  const local = prune(current?.graph ?? { nodes: [], edges: [] }, [nodeId]);
  const removedPreferences = local.deleted.filter(id => savedIds.has(id));
  if (node.scope === "browser") removedPreferences.push(nodeId);
  const preferenceClosure = prune({ nodes: state.preferences, edges: [] }, removedPreferences);
  const globalDeleted = unique([...state.deleted_preference_ids, ...preferenceClosure.deleted]);
  const global = globalDeleted.length > state.deleted_preference_ids.length;
  const globalExcluded = unique([...state.excluded_message_ids, ...preferenceClosure.excluded]);
  const conversations = state.conversations.map(c => {
    if (!global && c.id !== conversationId) return c;
    const result = prune(c.graph, [...c.deleted_node_ids, ...globalDeleted, ...(c.id === conversationId ? [nodeId] : [])]);
    const excluded = unique([...c.excluded_message_ids, ...globalExcluded, ...result.excluded]);
    if (global) globalExcluded.push(...result.excluded);
    return { ...c, graph: result.graph, deleted_node_ids: unique(result.deleted), excluded_message_ids: excluded,
      messages: excludeMessages(c.messages, result.deleted, excluded) };
  });
  return { ...state, conversations: conversations.map(c => ({ ...c,
      messages: excludeMessages(c.messages, c.deleted_node_ids, globalExcluded) })),
    preferences: state.preferences.filter(p => !globalDeleted.includes(p.id)),
    deleted_preference_ids: globalDeleted, excluded_message_ids: unique(globalExcluded) };
}

export function mergeConversationGraph(state: BrowserState, conversationId: string, incoming: ConversationGraph): BrowserState {
  const preferences = new Map(state.preferences.map(p => [p.id, p]));
  for (const node of incoming.nodes) {
    if (node.scope === "browser" && node.kind === "context" && !state.deleted_preference_ids.includes(node.id)) preferences.set(node.id, node);
  }
  const saved = [...preferences.values()].slice(-20);
  return { ...state, preferences: saved, conversations: state.conversations.map(c => {
    if (c.id !== conversationId) return c;
    const nodes = new Map(incoming.nodes.filter(n => n.scope !== "browser").map(n => [n.id, n]));
    for (const pref of saved) nodes.set(pref.id, pref);
    const result = prune({ nodes: [...nodes.values()], edges: incoming.edges }, [...c.deleted_node_ids, ...state.deleted_preference_ids]);
    return { ...c, graph: fitGraph(result.graph), updated_at: new Date().toISOString() };
  }) };
}

export function requestFor(state: BrowserState, conversationId: string) {
  const conversation = state.conversations.find(c => c.id === conversationId);
  if (!conversation) throw new Error("Conversation no longer exists");
  const deleted = unique([...conversation.deleted_node_ids, ...state.deleted_preference_ids]);
  const excluded = unique([...conversation.excluded_message_ids, ...state.excluded_message_ids]);
  const graph = prune(conversation.graph, deleted).graph;
  return { conversation_id: conversation.id,
    messages: conversation.messages.filter(m => !m.excluded && !excluded.includes(m.id) && !m.context_node_ids.some(id => deleted.includes(id)))
      .slice(-40).map(({ id, role, content, context_node_ids }) => ({ id, role, content, context_node_ids })),
    graph, preferences: state.preferences.filter(p => !deleted.includes(p.id)),
    deleted_node_ids: deleted, excluded_message_ids: excluded };
}

const stringList = (value: unknown, limit = 1000): string[] => Array.isArray(value)
  ? value.filter((v): v is string => typeof v === "string" && identifier.test(v)).slice(-limit) : [];

function graphNode(value: unknown): GraphNode | null {
  if (!value || typeof value !== "object") return null;
  const node = value as Record<string, unknown>;
  if (typeof node.id !== "string" || !identifier.test(node.id) || typeof node.label !== "string" || !node.label
      || !["agent", "tool", "observation", "context", "entity"].includes(String(node.kind))) return null;
  const scope = ["application", "conversation", "browser"].includes(String(node.scope)) ? node.scope as GraphNode["scope"] : "conversation";
  if ((scope === "application") !== ["agent", "tool"].includes(String(node.kind))) return null;
  if (scope === "browser" && (node.kind !== "context" || typeof node.preference_key !== "string"
      || !/^[a-z0-9_-]{1,60}$/.test(node.preference_key) || node.id !== `pref:${node.preference_key}`)) return null;
  const domains = ["general", "career", "projects", "music", "watching", "gaming", "web", "memory"];
  return { id: node.id, label: node.label.slice(0, 120), kind: node.kind as GraphNode["kind"], scope,
    description: typeof node.description === "string" ? node.description.slice(0, 2000) : "",
    domain: domains.includes(String(node.domain)) ? node.domain as GraphNode["domain"] : "general",
    provider: typeof node.provider === "string" ? node.provider.slice(0, 60) : "", available: node.available !== false,
    preference_key: typeof node.preference_key === "string" ? node.preference_key : null,
    source_ids: stringList(node.source_ids, 20), source_message_ids: stringList(node.source_message_ids, 40),
    url: typeof node.url === "string" && /^https?:\/\//.test(node.url) ? node.url.slice(0, 2048) : null,
    observed_at: typeof node.observed_at === "string" && !Number.isNaN(Date.parse(node.observed_at)) ? node.observed_at : null,
    expires_at: typeof node.expires_at === "string" && !Number.isNaN(Date.parse(node.expires_at)) ? node.expires_at : null };
}

function restoreGraph(value: unknown): ConversationGraph {
  if (!value || typeof value !== "object") return { nodes: [], edges: [] };
  const raw = value as Record<string, unknown>;
  const nodes = [...new Map((Array.isArray(raw.nodes) ? raw.nodes : []).map(graphNode).filter(n => n !== null).map(n => [n.id, n])).values()].slice(0, 120);
  const ids = new Set(nodes.map(n => n.id));
  const edges = (Array.isArray(raw.edges) ? raw.edges : []).filter(e => e && typeof e.id === "string" && identifier.test(e.id)
    && ids.has(e.source) && ids.has(e.target) && typeof e.relation === "string" && e.relation.length > 0)
    .slice(0, 240).map(e => ({ id: e.id, source: e.source, target: e.target, relation: e.relation.slice(0, 60) }));
  return { nodes, edges: [...new Map(edges.map(e => [e.id, e])).values()] };
}

export function restoreState(serialized: string | null): BrowserState {
  try {
    const raw = JSON.parse(serialized ?? "null");
    if (!raw || raw.version !== 1 || !Array.isArray(raw.conversations)) return emptyState();
    const preferences = (Array.isArray(raw.preferences) ? raw.preferences : []).map(graphNode)
      .filter((p: GraphNode | null): p is GraphNode => p?.scope === "browser").slice(-20);
    const conversations: Conversation[] = raw.conversations.filter((c: Record<string, unknown>) => c && typeof c.id === "string" && identifier.test(c.id))
      .slice(-12).map((c: Record<string, unknown>) => ({
        id: c.id as string, title: typeof c.title === "string" ? c.title.slice(0, 80) : "Conversation",
        updated_at: typeof c.updated_at === "string" ? c.updated_at : new Date().toISOString(),
        graph: restoreGraph(c.graph), deleted_node_ids: stringList(c.deleted_node_ids), excluded_message_ids: stringList(c.excluded_message_ids),
        messages: (Array.isArray(c.messages) ? c.messages : []).filter(m => m && typeof m.id === "string" && identifier.test(m.id)
          && ["user", "assistant"].includes(m.role) && typeof m.content === "string" && m.content.length > 0).slice(-60)
          .map(m => ({ id: m.id, role: m.role, content: m.content.slice(0, m.role === "user" ? 4000 : 12000),
                      context_node_ids: stringList(m.context_node_ids, 120), excluded: m.excluded === true })),
      }));
    if (!conversations.length) conversations.push(newConversation(preferences));
    const state: BrowserState = { version: 1,
      reset_at: Number.isSafeInteger(raw.reset_at) && raw.reset_at >= 0 ? raw.reset_at : 0,
      active_id: conversations.some(c => c.id === raw.active_id) ? raw.active_id : conversations[0].id,
      conversations, preferences, deleted_preference_ids: stringList(raw.deleted_preference_ids), excluded_message_ids: stringList(raw.excluded_message_ids) };
    state.preferences = state.preferences.filter(p => !state.deleted_preference_ids.includes(p.id));
    state.conversations = state.conversations.map(c => {
      const result = prune(c.graph, [...c.deleted_node_ids, ...state.deleted_preference_ids]);
      return { ...c, graph: result.graph, messages: excludeMessages(c.messages, result.deleted,
        [...c.excluded_message_ids, ...state.excluded_message_ids, ...result.excluded]) };
    });
    return state;
  } catch { return emptyState(); }
}

export function mergeBrowserStates(current: BrowserState, incoming: BrowserState): BrowserState {
  // Only an explicit clear advances the reset generation. Ordinary tab writes
  // can add deletion knowledge, but cannot erase what another tab has forgotten.
  if (incoming.reset_at < current.reset_at) return current;
  if (incoming.reset_at > current.reset_at) return incoming;
  const preferences = new Map([...current.preferences, ...incoming.preferences].map(p => [p.id, p]));
  const closure = prune({ nodes: [...preferences.values()], edges: [] },
    unique([...current.deleted_preference_ids, ...incoming.deleted_preference_ids]));
  const deleted = unique(closure.deleted).sort();
  const excluded = unique([...current.excluded_message_ids, ...incoming.excluded_message_ids, ...closure.excluded]).sort();
  const saved = closure.graph.nodes.sort((a, b) => a.id.localeCompare(b.id)).slice(-20);
  const previous = new Map(current.conversations.map(c => [c.id, c]));
  const combined = new Map([...current.conversations, ...incoming.conversations].map(c => [c.id, c]));
  const conversations = [...combined.values()].map(c => {
    const old = previous.get(c.id);
    const result = prune(c.graph, unique([...c.deleted_node_ids, ...(old?.deleted_node_ids ?? []), ...deleted]));
    const omitted = unique([...c.excluded_message_ids, ...(old?.excluded_message_ids ?? []), ...excluded, ...result.excluded,
      ...(old?.messages.filter(m => m.excluded).map(m => m.id) ?? [])]).sort();
    return { ...c, graph: fitGraph(result.graph), deleted_node_ids: unique(result.deleted).sort(), excluded_message_ids: omitted,
      messages: excludeMessages(c.messages, result.deleted, omitted) };
  }).sort((a, b) => a.updated_at.localeCompare(b.updated_at) || a.id.localeCompare(b.id)).slice(-12);
  return { ...incoming, preferences: saved, deleted_preference_ids: deleted, excluded_message_ids: excluded, conversations,
    active_id: conversations.some(c => c.id === incoming.active_id) ? incoming.active_id : conversations[conversations.length - 1].id };
}
