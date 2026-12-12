import test from "node:test";
import assert from "node:assert/strict";
import { emptyState, newConversation, startNewConversation, forgetNode, mergeBrowserStates, mergeConversationGraph, requestFor, restoreState } from "../lib/storage.ts";

const preference = { id: "pref:brevity", kind: "context" as const, label: "Brief answers", scope: "browser" as const, preference_key: "brevity", source_ids: [], source_message_ids: ["source"] };

test("repeated new-conversation requests reuse the empty thread without evicting history", () => {
  const state = emptyState();
  state.preferences = [preference];
  state.conversations = Array.from({ length: 11 }, (_, i) => ({ ...newConversation(), title: `History ${i}`,
    messages: [{ id: `message:${i}`, role: "user" as const, content: `Question ${i}`, context_node_ids: [] }] }));
  state.active_id = state.conversations[0].id;
  const started = startNewConversation(state);
  assert.equal(started.conversations.length, 12);
  assert.deepEqual(started.conversations.at(-1)?.graph.nodes, [preference]);
  let repeated = started;
  for (let i = 0; i < 30; i++) repeated = startNewConversation(repeated);
  assert.equal(repeated, started);
  assert.ok(state.conversations.every(c => repeated.conversations.some(retained => retained.id === c.id)));
  const fromHistory = startNewConversation({ ...started, active_id: state.active_id });
  assert.equal(fromHistory.active_id, started.active_id);
  assert.equal(fromHistory.conversations.length, 12);
});

test("new conversations still start after a real turn and retain the twelve-thread limit", () => {
  const state = emptyState();
  state.conversations = Array.from({ length: 12 }, (_, i) => ({ ...newConversation(), title: `History ${i}`,
    messages: [{ id: `message:${i}`, role: "user" as const, content: `Question ${i}`, context_node_ids: [] }] }));
  state.active_id = state.conversations.at(-1)!.id;
  const started = startNewConversation(state);
  assert.equal(started.conversations.length, 12);
  assert.equal(started.conversations.filter(c => !c.messages.length).length, 1);
  assert.ok(!started.conversations.some(c => c.id === state.conversations[0].id));
});

test("forgetting a saved preference removes every reference and excludes its source from later requests", () => {
  const state = emptyState();
  state.preferences = [preference];
  const first = newConversation([preference]);
  first.messages = [{ id: "source", role: "user", content: "Please keep responses brief", context_node_ids: [] },
    { id: "reply", role: "assistant", content: "I will", context_node_ids: [preference.id] }];
  const second = newConversation([preference]);
  state.conversations = [first, second];
  const clean = forgetNode(state, first.id, preference.id);
  assert.equal(clean.preferences.length, 0);
  assert.ok(clean.conversations.every(c => c.graph.nodes.length === 0));
  assert.ok(clean.deleted_preference_ids.includes(preference.id));
  assert.equal(requestFor(clean, first.id).messages.length, 0);
});

test("removing conversation context does not remove a same-named entity in another conversation", () => {
  const state = emptyState();
  const node = { id: "python", kind: "entity" as const, label: "Python", scope: "conversation" as const };
  const a = newConversation(), b = newConversation();
  a.graph.nodes = [node]; b.graph.nodes = [node];
  state.conversations = [a, b];
  const clean = forgetNode(state, a.id, "python");
  assert.equal(clean.conversations[0].graph.nodes.length, 0);
  assert.equal(clean.conversations[1].graph.nodes.length, 1);
});

test("late events and restored snapshots cannot resurrect a deleted preference", () => {
  const state = emptyState();
  state.preferences = [preference];
  state.conversations = [newConversation([preference])];
  const clean = forgetNode(state, state.conversations[0].id, preference.id);
  const merged = mergeConversationGraph(clean, state.conversations[0].id, { nodes: [preference], edges: [] });
  assert.equal(merged.preferences.length, 0);
  assert.equal(merged.conversations[0].graph.nodes.length, 0);
  assert.equal(restoreState(JSON.stringify(merged)).preferences.length, 0);
});

test("malformed browser storage recovers without crashing", () => {
  assert.equal(restoreState("{broken").conversations.length, 1);
  assert.equal(restoreState(JSON.stringify({ version: 1, conversations: [null] })).conversations.length, 1);
});

test("removing evidence also removes dependent context", () => {
  const state = emptyState(), conversation = newConversation();
  conversation.graph.nodes = [
    { id: "evidence", kind: "observation", label: "A result", scope: "conversation", source_ids: ["span:one"] },
    { id: "derived", kind: "context", label: "A summary", scope: "conversation", source_ids: ["evidence"] },
  ];
  state.conversations = [conversation];
  const clean = forgetNode(state, conversation.id, "evidence");
  assert.deepEqual(clean.conversations[0].graph.nodes, []);
  assert.ok(clean.conversations[0].deleted_node_ids.includes("derived"));
});

test("removing evidence also forgets saved preferences derived from it", () => {
  const state = emptyState(), a = newConversation(), b = newConversation();
  const saved = { ...preference, source_ids: ["evidence"] };
  state.preferences = [saved];
  a.graph.nodes = [{ id: "evidence", kind: "observation", label: "Evidence", scope: "conversation" }, saved];
  b.graph.nodes = [saved];
  state.conversations = [a, b];
  const clean = forgetNode(state, a.id, "evidence");
  assert.equal(clean.preferences.length, 0);
  assert.equal(clean.conversations[1].graph.nodes.length, 0);
});

test("cross-tab reconciliation preserves local deletion without affecting other conversations", () => {
  const state = emptyState(), a = newConversation(), b = newConversation();
  const node = { id: "context:style", kind: "context" as const, label: "Short paragraphs", scope: "conversation" as const, source_message_ids: ["source"] };
  a.graph.nodes = [node]; b.graph.nodes = [node];
  a.messages = [{ id: "source", role: "user", content: "Use short paragraphs", context_node_ids: [] }];
  state.conversations = [a, b]; state.active_id = a.id;
  const deleted = forgetNode(state, a.id, node.id);
  const merged = mergeBrowserStates(deleted, restoreState(JSON.stringify(state)));
  assert.equal(merged.conversations.find(c => c.id === a.id)?.graph.nodes.length, 0);
  assert.equal(merged.conversations.find(c => c.id === b.id)?.graph.nodes.length, 1);
  assert.equal(requestFor(merged, a.id).messages.length, 0);
});
