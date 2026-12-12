"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { apiUrl, type ConversationGraph, type GraphNode, type Message, type Span, type TraceRun } from "@/lib/agent";
import { canPersist, getServerSnapshot, getSnapshot, subscribe, updateBrowser } from "@/lib/browser-store";
import { clearBrowserState, forgetNode, mergeConversationGraph, newConversation, requestFor, STORAGE_KEY } from "@/lib/storage";
import { readEvents } from "@/lib/sse";
import GraphPanel from "./GraphPanel";
import MessageBody from "./MessageBody";
import DetailsTabs, { type DetailView } from "./DetailsTabs";
import TracePanel, { type TraceEntry } from "./TracePanel";

const EMPTY_GRAPH: ConversationGraph = { nodes: [], edges: [] };
const PROMPTS = ["What are you working on?", "Tell me about your experience", "What have you been listening to?", "Show me a project you're proud of"];
function finishTrace(run: TraceRun, status: string, now: number): TraceRun {
  const elapsed = run.duration_ms ?? Math.max(0, now - (run.started_at ?? now));
  return { ...run, status, duration_ms: elapsed, spans: run.spans.map(span => span.status === "running"
    ? { ...span, status: status === "cancelled" ? "cancelled" : "error", end_ms: elapsed, duration_ms: Math.max(0, elapsed - span.start_ms) } : span) };
}
async function fetchTopology(signal?: AbortSignal): Promise<ConversationGraph> {
  const response = await fetch(apiUrl("topology"), { signal });
  if (!response.ok) throw new Error();
  const result = await response.json();
  if (!Array.isArray(result.graph?.nodes)) throw new Error();
  return result.graph;
}

export default function Workspace() {
  const memory = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  const [topology, setTopology] = useState<ConversationGraph | null>(null);
  const [connectionError, setConnectionError] = useState("");
  const [input, setInput] = useState("");
  const [pending, setPending] = useState<{ id: string; conversationId: string; text: string } | null>(null);
  const [runs, setRuns] = useState<Record<string, TraceRun>>({});
  const [detailView, setDetailView] = useState<DetailView>("graph");
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(null);
  const [hoveredSpan, setHoveredSpan] = useState<Span | null>(null);
  const [selectedSpanId, setSelectedSpanId] = useState<string | null>(null);
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const active = useRef<{ controller: AbortController; id: string; conversationId: string; text: string; generation: number } | null>(null);
  const generation = useRef(0);
  const thread = useRef<HTMLDivElement>(null);
  const followThread = useRef(true);
  const conversation = memory?.conversations.find(c => c.id === memory.active_id);
  const messages = useMemo<Message[]>(() => [
    ...(conversation?.messages ?? []),
    ...(pending?.conversationId === conversation?.id && pending && !conversation?.messages.some(message => message.id === pending.id) ? [{ id: pending.id, role: "assistant" as const,
      content: pending.text, context_node_ids: [] }] : []),
  ], [conversation, pending]);
  const traceEntries = useMemo<TraceEntry[]>(() => {
    let question = "Response";
    return messages.flatMap(message => {
      if (message.role === "user") question = message.content.slice(0, 70);
      return runs[message.id] ? [{ messageId: message.id, label: question, run: runs[message.id] }] : [];
    });
  }, [messages, runs]);

  const receiveTopology = useCallback((value: ConversationGraph) => { setTopology(value); setConnectionError(""); }, []);
  const topologyError = useCallback((error: unknown) => {
    if (!(error instanceof Error && error.name === "AbortError")) setConnectionError("The live tools are unavailable. You can retry the connection or browse the timeline and writing.");
  }, []);
  useEffect(() => { const controller = new AbortController(); void fetchTopology(controller.signal).then(receiveTopology).catch(topologyError);
    return () => controller.abort(); }, [receiveTopology, topologyError]);
  useEffect(() => {
    const cancel = (event: StorageEvent) => {
      if (event.key === STORAGE_KEY || event.key === null) {
        active.current?.controller.abort(); active.current = null; generation.current++;
        setPending(null); setNotice("Browser memory changed in another tab. The active response was stopped.");
      }
    };
    window.addEventListener("storage", cancel);
    return () => { window.removeEventListener("storage", cancel); active.current?.controller.abort(); active.current = null; };
  }, []);
  useEffect(() => {
    if (followThread.current && thread.current) thread.current.scrollTop = conversation?.messages.length || pending?.text !== undefined ? thread.current.scrollHeight : 0;
  }, [conversation?.messages.length, pending?.text]);

  const graph = useMemo(() => {
    const current = conversation?.graph ?? EMPTY_GRAPH;
    const structural = topology?.nodes ?? current.nodes.filter(n => n.scope === "application");
    const deleted = new Set([...(conversation?.deleted_node_ids ?? []), ...(memory?.deleted_preference_ids ?? [])]);
    const nodes = new Map(structural.map(n => [n.id, n]));
    for (const node of current.nodes) if (node.scope === "conversation" && !deleted.has(node.id)) nodes.set(node.id, node);
    for (const node of memory?.preferences ?? []) if (!deleted.has(node.id)) nodes.set(node.id, node);
    const edges = new Map([...(topology?.edges ?? []), ...current.edges].filter(e => nodes.has(e.source) && nodes.has(e.target)).map(e => [e.id, e]));
    return { nodes: [...nodes.values()], edges: [...edges.values()] };
  }, [conversation, memory?.preferences, memory?.deleted_preference_ids, topology]);
  const spans = useMemo(() => {
    const ids = new Set(conversation?.messages.map(m => m.id) ?? []);
    if (pending?.conversationId === conversation?.id && pending) ids.add(pending.id);
    return Object.entries(runs).filter(([id]) => ids.has(id)).flatMap(([, run]) => run.spans);
  }, [conversation, pending, runs]);
  const focusedSpan = hoveredSpan ?? spans.find(s => s.id === selectedSpanId) ?? spans.find(s => s.edge_id === hoveredEdge) ?? null;
  const selectedNode = graph.nodes.find(n => n.id === selectedNodeId) ?? null;
  const currentTrace = traceEntries.find(entry => entry.messageId === selectedTraceId) ?? traceEntries[traceEntries.length - 1];

  const changeView = (view: DetailView, focus = false) => {
    setDetailView(view); setHoveredSpan(null); setHoveredEdge(null);
    if (focus) document.getElementById(`conversation-${view}-tab`)?.focus();
  };
  const viewTrace = (id: string) => {
    setSelectedTraceId(id); setSelectedSpanId(null); setSelectedNodeId(null); changeView("trace", true);
  };
  const inspectEdge = (id: string) => {
    for (const entry of [...traceEntries].reverse()) {
      const span = [...entry.run.spans].reverse().find(item => item.edge_id === id);
      if (span) { setSelectedTraceId(entry.messageId); setSelectedSpanId(span.id); setSelectedNodeId(null); changeView("trace", true); break; }
    }
  };

  const appendMessage = (conversationId: string, message: Message) => updateBrowser(state => ({ ...state,
    conversations: state.conversations.map(c => c.id === conversationId ? { ...c,
      messages: [...c.messages, message].slice(-60), updated_at: new Date().toISOString() } : c) }));

  const stop = () => {
    const running = active.current;
    if (!running) return;
    running.controller.abort(); active.current = null; generation.current++;
    const stoppedAt = performance.now();
    setRuns(previous => {
      const run = previous[running.id];
      if (!run) return previous;
      return { ...previous, [running.id]: finishTrace(run, "cancelled", stoppedAt) };
    });
    appendMessage(running.conversationId, { id: running.id, role: "assistant", content: running.text || "Response stopped.", context_node_ids: [], excluded: true });
    setPending(null);
  };

  const send = async (text: string) => {
    text = text.trim();
    const state = getSnapshot();
    if (!text || text.length > 4000 || !state || active.current) return;
    const conversationId = state.active_id, assistantId = crypto.randomUUID();
    const user: Message = { id: crypto.randomUUID(), role: "user", content: text, context_node_ids: [] };
    updateBrowser(previous => ({ ...previous, conversations: previous.conversations.map(c => c.id === conversationId
      ? { ...c, title: c.messages.length ? c.title : text.slice(0, 60), messages: [...c.messages, user].slice(-59), updated_at: new Date().toISOString() } : c) }));
    setInput(""); setNotice(""); setSelectedSpanId(null); setSelectedTraceId(assistantId); followThread.current = true;
    const controller = new AbortController(), currentGeneration = ++generation.current;
    active.current = { controller, id: assistantId, conversationId, text: "", generation: currentGeneration };
    setPending({ id: assistantId, conversationId, text: "" });
    setRuns(previous => ({ ...previous, [assistantId]: { id: assistantId, spans: [], status: "running" } }));
    const timeout = setTimeout(() => controller.abort(), 120000);
    let accumulated = "", contextIds: string[] = [], complete = false, successful = false;
    const errors: string[] = [];
    try {
      const snapshot = getSnapshot();
      if (!snapshot) throw new Error("Browser memory is unavailable.");
      const response = await fetch(apiUrl("chat"), { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestFor(snapshot, conversationId)), signal: controller.signal });
      if (!response.ok || !response.body) throw new Error(response.status === 429
        ? "Too many requests. Please wait a minute and try again." : "The response could not start. Please try again.");
      for await (const event of readEvents(response.body)) {
        if (generation.current !== currentGeneration || active.current?.id !== assistantId) break;
        if (event.type === "run_start") {
          updateBrowser(current => mergeConversationGraph(current, conversationId, event.graph));
          const startedAt = performance.now();
          setRuns(previous => ({ ...previous, [assistantId]: { ...previous[assistantId], id: event.run_id, started_at: startedAt } }));
        } else if (event.type === "text") {
          accumulated = (accumulated + event.delta).slice(0, 12000);
          if (active.current) active.current.text = accumulated;
          setPending({ id: assistantId, conversationId, text: accumulated });
        } else if (event.type === "span_start") {
          setRuns(previous => ({ ...previous, [assistantId]: { ...previous[assistantId],
            spans: [...previous[assistantId].spans, { ...event, status: "running" }] } }));
        } else if (event.type === "span_end") {
          setRuns(previous => ({ ...previous, [assistantId]: { ...previous[assistantId],
            spans: previous[assistantId].spans.map(span => span.id === event.id ? { ...span, ...event } : span) } }));
        } else if (event.type === "graph_patch") {
          updateBrowser(current => {
            const prior = current.conversations.find(c => c.id === conversationId)?.graph ?? EMPTY_GRAPH;
            const nodes = new Map(prior.nodes.map(n => [n.id, n]));
            const edges = new Map(prior.edges.map(e => [e.id, e]));
            event.nodes.forEach(n => nodes.set(n.id, n)); event.edges.forEach(e => edges.set(e.id, e));
            return mergeConversationGraph(current, conversationId, { nodes: [...nodes.values()], edges: [...edges.values()] });
          });
        } else if (event.type === "error") errors.push(event.message);
        else if (event.type === "done") {
          complete = true; successful = event.status === "success"; contextIds = event.context_node_ids;
          updateBrowser(current => mergeConversationGraph(current, conversationId, event.graph));
          setRuns(previous => ({ ...previous, [assistantId]: { ...previous[assistantId], status: event.status, duration_ms: event.duration_ms } }));
          break;
        }
      }
      if (!complete && generation.current === currentGeneration) throw new Error("The connection ended before the response finished. Please retry.");
    } catch (error) {
      if (generation.current !== currentGeneration || active.current?.id !== assistantId) return;
      errors.push(error instanceof Error && error.name === "AbortError" ? "The response timed out. Please try again." : error instanceof Error ? error.message : "The response failed. Please try again.");
    } finally {
      clearTimeout(timeout);
      if (generation.current === currentGeneration && active.current?.id === assistantId) {
        const content = [accumulated, ...errors].filter(Boolean).join("\n\n") || "No answer was returned. Please try again.";
        appendMessage(conversationId, { id: assistantId, role: "assistant", content: content.slice(0, 12000), context_node_ids: contextIds, excluded: !successful });
        const endedAt = performance.now();
        setRuns(previous => ({ ...previous, [assistantId]: finishTrace(previous[assistantId], complete ? previous[assistantId].status : "error", endedAt) }));
        active.current = null; setPending(null);
      }
    }
  };

  const startConversation = () => {
    stop(); setSelectedNodeId(null); setSelectedSpanId(null); setSelectedTraceId(null);
    updateBrowser(state => { const next = newConversation(state.preferences); return { ...state, active_id: next.id,
      conversations: [...state.conversations, next].slice(-12) }; });
  };
  const forget = (node: GraphNode) => {
    stop(); updateBrowser(state => forgetNode(state, state.active_id, node.id)); setSelectedNodeId(null);
    setNotice(node.scope === "browser" ? "Preference forgotten across conversations. Its source messages are excluded from future context."
      : "Removed from this conversation, including dependent context and source messages.");
  };

  return <div className="workspace">
    <header className="workspace-intro"><div><h1>Ask Aditya.</h1><p>A conversation about my work, projects, and the things I’m into.</p></div></header>
    <div className="workspace-grid"><section className="conversation-panel" aria-label="Chat with Aditya's AI representative">
      <div className="conversation-toolbar"><label className="sr-only" htmlFor="conversation-picker">Saved conversations</label>
        <select id="conversation-picker" value={memory?.active_id ?? ""} disabled={!memory} onChange={event => { stop(); setSelectedNodeId(null); setSelectedSpanId(null);
          const id = event.target.value; updateBrowser(state => ({ ...state, active_id: id })); }}>
          {!memory && <option>Loading conversations…</option>}{memory?.conversations.map(c => <option value={c.id} key={c.id}>{c.title}</option>)}
        </select><button className="subtle-button" onClick={startConversation} disabled={!memory}>New conversation</button></div>
      {connectionError && <div className="inline-notice error" role="status">{connectionError} <button onClick={() => void fetchTopology().then(receiveTopology).catch(topologyError)}>Reconnect</button></div>}
      <div className="message-thread" ref={thread} onScroll={() => { if (thread.current) followThread.current = thread.current.scrollHeight - thread.current.scrollTop - thread.current.clientHeight < 100; }}>
        {!conversation?.messages.length && !pending && <div className="conversation-empty"><span className="agent-mark" aria-hidden="true">AT</span>
          <h2>Where would you like to start?</h2><p>Ask about my experience, explore a project, or see what I’ve been listening to. My AI representative can look things up as we talk.</p>
          <div className="suggested-prompts">{PROMPTS.map(prompt => <button key={prompt} disabled={!memory} onClick={() => void send(prompt)}>{prompt}</button>)}</div></div>}
        {messages.map(message => {
          const streaming = pending?.id === message.id;
          const run = runs[message.id];
          return <article key={message.id} className={`conversation-message ${message.role} ${message.excluded ? "excluded" : ""}`}
            aria-live={streaming ? "polite" : undefined} aria-atomic={streaming ? false : undefined}>
            <div className="message-byline">{message.role === "user" ? "You" : "Aditya · AI"}
              {streaming && <span className="live-status">Working</span>}{message.excluded && <span>Excluded from future context</span>}</div>
            {streaming && !message.content ? <p className="thinking-indicator">Looking into that<span aria-hidden="true">…</span></p>
              : <MessageBody content={message.content} animate={message.role === "assistant" && !!run} />}
            {run && <button className="message-trace-link" onClick={() => viewTrace(message.id)}>
              <span>View trace</span><span>{run.status === "running" ? "Working" : `${run.spans.length} steps`}</span></button>}
          </article>;
        })}
      </div>
      <form className="chat-composer" onSubmit={event => { event.preventDefault(); void send(input); }}>
        <label htmlFor="chat-message" className="sr-only">Your message</label>
        <textarea id="chat-message" value={input} maxLength={4000} rows={2} placeholder="Ask me something…" disabled={!memory}
          onChange={event => setInput(event.target.value)} onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(input); } }} />
        <div className="composer-bottom"><span>{input.length > 3500 ? `${input.length}/4000` : "Enter to send · Shift + Enter for a new line"}</span>
          {pending ? <button type="button" className="send-button" onClick={stop}>Stop</button> : <button className="send-button" type="submit" disabled={!memory || !input.trim()}>Send</button>}</div>
      </form>
      {notice && <p className="inline-notice" role="status">{notice}</p>}
      <div className="memory-footer"><p>{canPersist() ? "Your 12 most recent conversations stay in this browser. Traces last for this visit." : "Browser storage is unavailable. Memory will last for this visit."}</p>
        <div><button className="subtle-button" onClick={() => { const pref = memory?.preferences[0]; if (pref) { setSelectedNodeId(pref.id); changeView("graph", true); } else setNotice("No preferences saved yet. Ask the agent to remember a preference, then select its Context node to remove it."); }}>{memory?.preferences.length ?? 0} saved preferences</button>
          <button className="subtle-button" disabled={!memory} onClick={() => { if (window.confirm("Delete all conversations and preferences saved in this browser?")) { stop(); updateBrowser(clearBrowserState); setRuns({}); setNotice("All browser memory cleared."); } }}>Clear browser memory</button></div></div>
    </section>
    <aside className="workspace-aside"><DetailsTabs view={detailView} onChange={changeView}
      nodeCount={graph.nodes.length} stepCount={currentTrace?.run.spans.length ?? 0} running={!!pending}
      graph={<GraphPanel graph={graph} spans={spans} focusedSpan={focusedSpan} selectedNode={selectedNode} active={detailView === "graph"}
        onSelectNode={node => { setSelectedNodeId(node?.id ?? null); setSelectedSpanId(null); }} onForget={forget}
        onHoverEdge={setHoveredEdge} onSelectEdge={inspectEdge} />}
      trace={<TracePanel entries={traceEntries} selectedId={selectedTraceId} focusedSpan={focusedSpan} selectedSpanId={selectedSpanId} active={detailView === "trace"}
        onChoose={id => { setSelectedTraceId(id); setSelectedSpanId(null); setHoveredSpan(null); }}
        onHover={setHoveredSpan} onSelect={span => { setSelectedSpanId(span.id); setSelectedNodeId(null); }}
        onClose={() => setSelectedSpanId(null)} onShowGraph={() => { setSelectedNodeId(null); changeView("graph", true); }} />} />
    </aside></div>
  </div>;
}
