import { test, expect } from "@playwright/test";

test("new conversation reuses an empty thread under rapid clicks and preserves saved history", async ({ page }) => {
  const conversations = Array.from({ length: 12 }, (_, i) => ({ id: `conversation:${i}`, title: `Saved ${i}`,
    updated_at: new Date(1700000000000 + i * 1000).toISOString(),
    messages: [{ id: `message:${i}`, role: "user", content: `Question ${i}`, context_node_ids: [] }],
    graph: { nodes: [], edges: [] }, deleted_node_ids: [], excluded_message_ids: [] }));
  await page.addInitScript(state => localStorage.setItem("aditya-conversations-v1", JSON.stringify(state)), {
    version: 1, reset_at: 0, active_id: "conversation:11", conversations, preferences: [],
    deleted_preference_ids: [], excluded_message_ids: [],
  });
  await page.goto("/");
  const button = page.getByRole("button", { name: "New conversation", exact: true });
  await expect(button).toBeEnabled();
  await button.evaluate(element => { for (let i = 0; i < 30; i++) (element as HTMLButtonElement).click(); });
  await expect(button).toBeDisabled();
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem("aditya-conversations-v1")!));
  expect(saved.conversations).toHaveLength(12);
  expect(saved.conversations.filter((c: { messages: unknown[] }) => !c.messages.length)).toHaveLength(1);
  for (let i = 1; i < 12; i++) expect(saved.conversations.some((c: { id: string }) => c.id === `conversation:${i}`)).toBe(true);
  await page.getByRole("combobox", { name: "Saved conversations" }).selectOption("conversation:11");
  await expect(button).toBeEnabled();
  await button.click();
  await expect(page.getByRole("combobox", { name: "Saved conversations" })).toHaveValue(saved.active_id);
  // Even a stale handler invocation that bypasses the disabled UI must stay idempotent.
  await button.evaluate(element => { (element as HTMLButtonElement).disabled = false;
    for (let i = 0; i < 30; i++) (element as HTMLButtonElement).click(); });
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem("aditya-conversations-v1")!).conversations.length)).toBe(12);
  await page.route("**/api/chat", async route => {
    const topology = (await (await page.request.get("http://localhost:8010/api/topology")).json()).graph;
    const events = [{ type: "run_start", run_id: "new-conversation:test", graph: topology },
      { type: "text", delta: "A real response." },
      { type: "done", run_id: "new-conversation:test", status: "success", duration_ms: 10, graph: topology, context_node_ids: [] }];
    await route.fulfill({ contentType: "text/event-stream", body: events.map(e => `data: ${JSON.stringify(e)}\n\n`).join("") });
  });
  await page.getByRole("textbox", { name: "Your message" }).fill("A new question");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("A real response.", { exact: true })).toBeVisible();
  await expect(button).toBeEnabled();
  await button.click();
  await expect(button).toBeDisabled();
  const afterTurn = await page.evaluate(() => JSON.parse(localStorage.getItem("aditya-conversations-v1")!));
  expect(afterTurn.active_id).not.toBe(saved.active_id);
  expect(afterTurn.conversations).toHaveLength(12);
  expect(afterTurn.conversations.find((c: { id: string }) => c.id === saved.active_id).messages).toHaveLength(2);
});

test("chat, trace inspection, saved preferences, deletion and reload work together", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.setViewportSize({ width: 1440, height: 1050 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Ask Aditya." })).toBeVisible();
  await expect(page.locator(".graph-count")).toHaveText(/\d+ nodes/);
  await expect(page.locator(".topology-canvas canvas")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight)).toBe(true);
  expect(await page.locator("nav").first().getByRole("link").allTextContents()).toEqual(["~/Aditya~/Aditya-Tapshalkar", "About", "Timeline", "Resume", "Writing"]);
  await page.screenshot({ path: "test-results/workspace-desktop-empty.png", fullPage: true });
  await page.route("**/api/chat", async route => {
    const request = route.request().postDataJSON();
    const response = await page.request.get("http://localhost:8010/api/topology");
    const topology = (await response.json()).graph;
    const nodes = [
      { id: "pref:brevity", kind: "context", label: "Brief responses", description: "Visitor prefers concise answers.", scope: "browser", domain: "memory", preference_key: "brevity", source_ids: [], source_message_ids: [request.messages.at(-1).id] },
      { id: "observation:career", kind: "observation", label: "Career evidence", description: "Education and experience from the resume repository.", scope: "conversation", domain: "career", source_ids: ["span:career"], source_message_ids: [request.messages.at(-1).id] },
      { id: "entity:portfolio", kind: "entity", label: "Portfolio website", scope: "conversation", domain: "projects", source_ids: ["observation:career"], source_message_ids: [] },
    ];
    const edges = [{ id: "e:career", source: "tool:search_career", target: "observation:career", relation: "produced" },
      { id: "e:project", source: "observation:career", target: "entity:portfolio", relation: "describes" },
      { id: "e:preference", source: "agent:aditya", target: "pref:brevity", relation: "remembers" }];
    const graph = { nodes: [...topology.nodes, ...nodes], edges: [...topology.edges, ...edges] };
    const events = [
      { type: "run_start", run_id: "run:test", graph: topology },
      { type: "span_start", id: "span:model", name: "Agent model", kind: "model", node_id: "agent:aditya", start_ms: 0, input: { message_count: 1 } },
      { type: "span_end", id: "span:model", status: "success", end_ms: 90, duration_ms: 90 },
      { type: "span_start", id: "span:career", name: "Career & timeline", kind: "tool", node_id: "tool:search_career", edge_id: "uses:search_career", start_ms: 95, input: { query: "experience" } },
      { type: "span_end", id: "span:career", status: "success", end_ms: 280, duration_ms: 185, output: { source: "Resume repository", data: "Education and experience" } },
      { type: "span_start", id: "span:memory", name: "Remember context", kind: "tool", node_id: "tool:update_graph", edge_id: "uses:update_graph", start_ms: 290, input: { nodes: 3 } },
      { type: "graph_patch", nodes, edges },
      { type: "span_end", id: "span:memory", status: "success", end_ms: 330, duration_ms: 40, node_ids: nodes.map(n => n.id) },
      { type: "text", delta: "I’ll keep responses concise. You can explore my experience and projects in the timeline." },
      { type: "done", run_id: "run:test", status: "success", duration_ms: 450, graph, context_node_ids: nodes.map(n => n.id) },
    ];
    await route.fulfill({ status: 200, contentType: "text/event-stream", body: events.map(event => `data: ${JSON.stringify(event)}\n\n`).join("") });
  });
  await page.getByRole("textbox", { name: "Your message" }).fill("Remember that I prefer brief answers. Tell me about your experience.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("1 saved preferences", { exact: true })).toBeVisible();
  const otherTab = await page.context().newPage();
  await otherTab.goto("/");
  await expect(otherTab.getByRole("button", { name: "1 saved preferences", exact: true })).toBeVisible();
  const stale = await otherTab.evaluate(() => localStorage.getItem("aditya-conversations-v1")!);
  const originalCanvas = await page.locator(".topology-canvas canvas").elementHandle();
  await page.getByRole("tab", { name: "Trace", exact: true }).click();
  expect(await originalCanvas!.evaluate(canvas => canvas.isConnected)).toBe(true);
  await page.getByRole("button", { name: "Inspect Career & timeline, success" }).hover();
  await page.screenshot({ path: "test-results/workspace-desktop-trace.png", fullPage: true });
  await page.getByRole("button", { name: "Inspect Career & timeline, success" }).click();
  await expect(page.getByText("Input summary", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight)).toBe(true);
  await page.getByRole("button", { name: "View in graph", exact: true }).click();
  await expect(page.getByRole("tab", { name: "Graph", exact: true })).toHaveAttribute("aria-selected", "true");
  expect(await originalCanvas!.evaluate(canvas => canvas.isConnected)).toBe(true);
  await page.getByRole("tab", { name: "Graph", exact: true }).press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Trace", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("Input summary", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "1 saved preferences", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Brief responses" })).toBeVisible();
  await page.getByRole("button", { name: "Forget this preference everywhere" }).click();
  await expect(page.getByRole("button", { name: "0 saved preferences" })).toBeVisible();
  await otherTab.evaluate(value => localStorage.setItem("aditya-conversations-v1", value), stale);
  await expect(otherTab.getByRole("button", { name: "0 saved preferences" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem("aditya-conversations-v1")!).deleted_preference_ids)).toContain("pref:brevity");
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem("aditya-conversations-v1")!));
  expect(saved.deleted_preference_ids).toContain("pref:brevity");
  expect(saved.conversations[0].messages.every((message: { excluded: boolean }) => message.excluded)).toBe(true);
  await page.reload();
  await expect(page.getByRole("button", { name: "0 saved preferences" })).toBeVisible();
  await expect(page.locator(".waterfall")).toHaveCount(0);
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Clear browser memory", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Where would you like to start?" })).toBeVisible();
  await otherTab.evaluate(value => localStorage.setItem("aditya-conversations-v1", value), stale);
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem("aditya-conversations-v1")!).reset_at)).toBeGreaterThan(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Where would you like to start?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "0 saved preferences" })).toBeVisible();
  await otherTab.close();
  expect(errors).toEqual([]);
});

test("mobile workspace fits the viewport and timeline filters real repository data", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Ask Aditya." })).toBeVisible();
  await expect(page.locator(".graph-count")).toHaveText(/\d+ nodes/);
  await expect(page.locator(".topology-canvas canvas")).toBeVisible();
  await page.getByRole("tab", { name: "Trace", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Follow the next reply." })).toBeVisible();
  await page.getByRole("tab", { name: "Graph", exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollHeight <= window.innerHeight)).toBe(true);
  await page.screenshot({ path: "test-results/workspace-mobile.png", fullPage: true });
  await page.getByRole("link", { name: "Timeline", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "A little history." })).toBeVisible();
  await expect(page.locator(".timeline-entry")).not.toHaveCount(0);
  await page.getByRole("button", { name: "Education", exact: true }).click();
  await expect(page.locator(".timeline-slot:not(.is-filtered) .timeline-entry")).not.toHaveCount(0);
  await expect.poll(async () => page.locator(".timeline-slot.is-filtered").first().evaluate(element => element.getBoundingClientRect().height)).toBe(0);
  expect((await page.locator(".timeline-slot:not(.is-filtered) .timeline-date small").allTextContents()).every(value => value === "Education")).toBe(true);
  await page.screenshot({ path: "test-results/timeline-mobile.png", fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("fallback and tool outages stay visible in trace and composer", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const topologyResponse = await page.request.get("http://localhost:8010/api/topology");
  const topology = (await topologyResponse.json()).graph;
  const model = { provider: "primary", name: "primary-model", configured: true, fallback_provider: "backup", fallback_name: "backup-model" };
  const services: { service: string; state: string; code?: string; retry_at?: number; updated_at?: number }[] = [
    { service: "Model:primary:primary-model", state: "unavailable", code: "billing_unavailable", retry_at: Date.now() / 1000 + 900 },
    { service: "Model:backup:backup-model", state: "healthy", updated_at: Date.now() / 1000 },
    { service: "Spotify", state: "unavailable", code: "rate_limited", retry_at: Date.now() / 1000 + 60 },
  ];
  await page.route("**/api/topology", route => route.fulfill({ json: { graph: topology, model, services: [] } }));
  await page.route("**/api/status", route => route.fulfill({ json: { services } }));
  await page.route("**/api/chat", route => route.fulfill({ contentType: "text/event-stream", body: [
    { type: "run_start", run_id: "resilience", graph: topology },
    { type: "service_status", services },
    { type: "service_event", service: "Model:primary:primary-model", action: "fallback", target: "Model:backup:backup-model", at_ms: 20 },
    { type: "service_event", service: "Spotify", action: "cache_fallback", observed_at: "2026-12-11T12:00:00Z", at_ms: 25 },
    { type: "text", delta: "Here is what I can tell you from the last available listening data." },
    { type: "done", run_id: "resilience", status: "success", duration_ms: 100, graph: topology, context_node_ids: [] },
  ].map(event => `data: ${JSON.stringify(event)}\n\n`).join("") }));
  await page.goto("/");
  await page.getByRole("textbox", { name: "Your message" }).fill("What are you listening to?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.locator(".model-notice")).toContainText("backup model");
  await page.getByRole("tab", { name: "Trace", exact: true }).click();
  await expect(page.getByLabel("Service activity")).toContainText("Cached data");
  await expect(page.getByLabel("Service activity")).toContainText("Backup model");
  services[1] = { ...services[1], state: "unavailable", retry_at: Date.now() / 1000 + 60 };
  await page.route("**/api/topology", route => route.fulfill({ json: { graph: topology, model, services } }));
  await page.reload();
  await expect(page.locator(".model-notice")).toContainText("Chat is temporarily unavailable");
  await expect(page.getByRole("button", { name: "Send", exact: true })).toBeDisabled();
});

test("admission cooldown stops status polling once the wait expires", async ({ page }) => {
  await page.clock.install();
  let statusCalls = 0;
  await page.route("**/api/chat", route => route.fulfill({ status: 429, json: { code: "busy", message: "Chat is busy.", retry_after: 1 } }));
  await page.route("**/api/status", route => { statusCalls++; return route.fulfill({ json: { services: [] } }); });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Your message" }).fill("Hello");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Chat is busy.", { exact: true })).toBeVisible();
  await page.clock.fastForward(16000);
  await expect.poll(() => statusCalls).toBeGreaterThanOrEqual(1);
  await expect(page.locator(".model-notice")).toHaveCount(0);
  const afterRecovery = statusCalls;
  await page.clock.fastForward(60000);
  expect(statusCalls).toBe(afterRecovery);
});

test("tool-limit final answers remain normal saved replies with a trace notice", async ({ page }) => {
  const topology = (await (await page.request.get("http://localhost:8010/api/topology")).json()).graph;
  await page.route("**/api/chat", route => route.fulfill({ contentType: "text/event-stream", body: [
    { type: "run_start", run_id: "limit-summary", graph: topology },
    { type: "service_event", service: "Agent", action: "limit", reason: "tool_call_limit", at_ms: 250 },
    { type: "span_start", id: "summary", name: "Final response", kind: "model", node_id: "agent:aditya", start_ms: 260 },
    { type: "text", delta: "Your top artists include Artist A and Artist B." },
    { type: "span_end", id: "summary", status: "success", end_ms: 400, duration_ms: 140 },
    { type: "done", run_id: "limit-summary", status: "success", duration_ms: 400, graph: topology, context_node_ids: [] },
  ].map(event => `data: ${JSON.stringify(event)}\n\n`).join("") }));
  await page.goto("/");
  await page.getByRole("textbox", { name: "Your message" }).fill("Who are my favorite artists?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Your top artists include Artist A and Artist B.", { exact: true })).toBeVisible();
  await expect(page.locator(".conversation-message.assistant")).not.toHaveClass(/excluded/);
  await page.getByRole("tab", { name: "Trace", exact: true }).click();
  await expect(page.getByLabel("Service activity")).toContainText("Answering from available results");
  await page.reload();
  await expect(page.getByText("Your top artists include Artist A and Artist B.", { exact: true })).toBeVisible();
  await expect(page.locator(".conversation-message.assistant")).not.toHaveClass(/excluded/);
});
