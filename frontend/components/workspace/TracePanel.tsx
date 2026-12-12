"use client";

import type { Span, TraceRun } from "@/lib/agent";
import Waterfall from "./Waterfall";

export interface TraceEntry { messageId: string; label: string; run: TraceRun }
interface Props {
  entries: TraceEntry[]; selectedId: string | null; focusedSpan: Span | null; selectedSpanId: string | null;
  onChoose: (id: string) => void; onHover: (span: Span | null) => void; onSelect: (span: Span) => void;
  onClose: () => void; onShowGraph: () => void;
  active: boolean;
}

export default function TracePanel({ entries, selectedId, focusedSpan, selectedSpanId, onChoose, onHover, onSelect, onClose, onShowGraph, active }: Props) {
  const entry = entries.find(item => item.messageId === selectedId) ?? entries[entries.length - 1];
  const selected = selectedSpanId ? entry?.run.spans.find(span => span.id === selectedSpanId) : null;
  if (!entry) return <div className="trace-empty"><span className="trace-empty-mark" aria-hidden="true">···</span>
    <h3>Follow the next reply.</h3><p>Ask something to see the steps, tools, and timing behind the answer.</p><small>Traces last for this visit.</small></div>;
  return <div className="trace-panel">
    <div className="trace-picker"><label htmlFor="trace-response">Response</label><select id="trace-response" value={entry.messageId} onChange={event => onChoose(event.target.value)}>
      {entries.map((item, index) => <option key={item.messageId} value={item.messageId}>{index + 1}. {item.label}</option>)}
    </select></div>
    <Waterfall run={entry.run} active={active} focusedId={focusedSpan?.id} onHover={onHover} onSelect={onSelect} />
    {!!entry.run.events?.length && <ol className="trace-service-events" aria-label="Service activity">
      {entry.run.events.map((event, index) => <li key={index}><time>{((event.at_ms ?? 0) / 1000).toFixed(1)}s</time><div><strong>{event.action === "fallback" ? "Backup model" : event.action === "cache_fallback" ? "Cached data" : event.action === "retry" ? "Retrying" : event.action === "limit" ? "Answering from available results" : "Service unavailable"}</strong><span>{event.service.startsWith("Model:") ? "AI service" : event.service}{event.observed_at ? ` · Last updated ${new Date(event.observed_at).toLocaleString()}` : ""}</span>{event.failure?.message && <small>{event.failure.message}</small>}</div></li>)}
    </ol>}
    {selected && <section className="span-inspector" key={selected.id}>
      <div className="inspector-heading"><h3>{selected.name}</h3><button className="subtle-button" onClick={onClose}>Close</button></div>
      {selected.failure && <p className="service-state unavailable">{selected.failure.message}</p>}
      <p className="metadata">{selected.kind} · {selected.status}{selected.cache_status ? ` · ${selected.cache_status}` : ""}</p>
      <button className="trace-graph-button" onClick={onShowGraph}>View in graph</button>
      {selected.input !== undefined && <details open><summary>Input summary</summary><pre>{JSON.stringify(selected.input, null, 2)}</pre></details>}
      {selected.output !== undefined && <details open><summary>Result</summary><pre>{JSON.stringify(selected.output, null, 2)}</pre></details>}
      {selected.usage && <p className="metadata">{selected.usage.input_tokens ?? "—"} input tokens · {selected.usage.output_tokens ?? "—"} output tokens</p>}
    </section>}
  </div>;
}
