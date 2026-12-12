import test from "node:test";
import assert from "node:assert/strict";
import { getSnapshot, subscribe, updateBrowser } from "../lib/browser-store.ts";
import { clearBrowserState, emptyState, forgetNode, STORAGE_KEY } from "../lib/storage.ts";

test("stale cross-tab writes cannot replace known deletion state", () => {
  const data = new Map<string, string>();
  const callbacks = new Set<(event: { key: string; newValue: string }) => void>();
  Object.defineProperty(globalThis, "window", { configurable: true, value: {
    localStorage: { getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => data.set(key, value) },
    addEventListener: (_: string, callback: (event: { key: string; newValue: string }) => void) => callbacks.add(callback),
    removeEventListener: (_: string, callback: (event: { key: string; newValue: string }) => void) => callbacks.delete(callback),
  } });
  const initial = emptyState(), conversation = initial.conversations[0];
  const preference = { id: "pref:brevity", kind: "context" as const, label: "Brief answers",
    scope: "browser" as const, preference_key: "brevity", source_message_ids: ["source"] };
  initial.preferences = [preference]; conversation.graph.nodes = [preference];
  conversation.messages = [{ id: "source", role: "user", content: "Keep responses brief", context_node_ids: [] }];
  updateBrowser(() => initial);
  const unsubscribe = subscribe(() => {});
  const stale = JSON.stringify(initial);
  updateBrowser(state => forgetNode(state, conversation.id, preference.id));
  data.set(STORAGE_KEY, stale);
  callbacks.forEach(callback => callback({ key: STORAGE_KEY, newValue: stale }));
  assert.equal(getSnapshot()?.preferences.length, 0);
  assert.ok(getSnapshot()?.deleted_preference_ids.includes(preference.id));
  assert.ok(getSnapshot()?.conversations[0].messages[0].excluded);
  assert.ok(JSON.parse(data.get(STORAGE_KEY)!).deleted_preference_ids.includes(preference.id));
  updateBrowser(clearBrowserState);
  const reset = getSnapshot()!;
  assert.ok(reset.reset_at > 0);
  assert.equal(reset.deleted_preference_ids.length, 0);
  data.set(STORAGE_KEY, stale);
  callbacks.forEach(callback => callback({ key: STORAGE_KEY, newValue: stale }));
  assert.equal(getSnapshot()?.reset_at, reset.reset_at);
  assert.equal(getSnapshot()?.preferences.length, 0);
  assert.equal(getSnapshot()?.conversations[0].messages.length, 0);
  assert.equal(JSON.parse(data.get(STORAGE_KEY)!).reset_at, reset.reset_at);
  unsubscribe();
  Reflect.deleteProperty(globalThis, "window");
});
