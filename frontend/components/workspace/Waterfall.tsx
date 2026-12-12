"use client";

import type { Span, TraceRun } from "@/lib/agent";
import { useEffect, useState } from "react";

export function duration(ms: number) { return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`; }

interface Props { run: TraceRun; active: boolean; focusedId?: string; onHover: (span: Span | null) => void; onSelect: (span: Span) => void }

export default function Waterfall({ run, active, focusedId, onHover, onSelect }: Props) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    if (!active || run.status !== "running") return;
    const clock = setInterval(() => setNow(performance.now()), 80);
    return () => clearInterval(clock);
  }, [run.id, run.status, active]);
  const elapsed = run.status === "running" && now !== null && run.started_at !== undefined ? Math.max(0, now - run.started_at) : 0;
  const measured = Math.max(1, elapsed, run.duration_ms ?? 0, ...run.spans.map(s => s.end_ms ?? s.start_ms + 150));
  const total = run.status === "running" ? Math.max(1000, Math.ceil(measured / 1000) * 1000) : measured;
  return <section className="waterfall" aria-label="Execution trace">
    <div className="waterfall-heading"><span>{run.status === "running" ? "Working" : "Execution trace"}</span><span>{run.spans.length} steps{run.duration_ms !== undefined ? ` · ${duration(run.duration_ms)}` : ` · ${run.status}`}</span></div>
    <div className="trace-scale"><span>0</span><span>{duration(total)}</span></div>
    {run.spans.map(span => <button key={span.id} className={`trace-row ${focusedId === span.id ? "is-focused" : ""}`}
      onMouseEnter={() => onHover(span)} onMouseLeave={() => onHover(null)} onFocus={() => onHover(span)} onBlur={() => onHover(null)}
      onClick={() => onSelect(span)} aria-label={`Inspect ${span.name}, ${span.status}`}>
      <span className="trace-name"><i className={`trace-dot ${span.status}`} /><span>{span.name}</span>{span.cache_status === "hit" && <small>cached</small>}{span.cache_status === "stale" && <small>stale</small>}</span>
      <span className="trace-track"><i className={`trace-bar ${span.kind} ${span.status}`} style={{
        left: `${span.start_ms / total * 100}%`, width: `${Math.max(1.5, ((span.end_ms ?? measured) - span.start_ms) / total * 100)}%` }} /></span>
      <span className="trace-duration">{span.duration_ms !== undefined ? duration(span.duration_ms) : duration(Math.max(0, measured - span.start_ms))}</span>
    </button>)}
    {!run.spans.length && <p className="metadata">{run.status === "running" ? "Waiting for the first execution step…" : "No execution steps were recorded."}</p>}
    <p className="trace-note">Select a step to inspect its result or follow the connection in the graph.</p>
  </section>;
}
