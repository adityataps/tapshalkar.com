"use client";

import { useRef, type KeyboardEvent, type ReactNode } from "react";

export type DetailView = "graph" | "trace";
interface Props {
  view: DetailView; onChange: (view: DetailView) => void;
  graph: ReactNode; trace: ReactNode; nodeCount: number; stepCount: number; running: boolean;
}

export default function DetailsTabs({ view, onChange, graph, trace, nodeCount, stepCount, running }: Props) {
  const graphTab = useRef<HTMLButtonElement>(null), traceTab = useRef<HTMLButtonElement>(null);
  const keyboard = (event: KeyboardEvent) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? "graph" : event.key === "End" ? "trace" : view === "graph" ? "trace" : "graph";
    onChange(next); (next === "graph" ? graphTab : traceTab).current?.focus();
  };
  return <section className="details-panel" aria-label="Inside the conversation">
    <h2 className="sr-only">Inside the conversation</h2>
    <div className="details-tabs" role="tablist" aria-label="Conversation views" onKeyDown={keyboard}>
      <button ref={graphTab} role="tab" id="conversation-graph-tab" aria-controls="conversation-graph-view"
        aria-selected={view === "graph"} tabIndex={view === "graph" ? 0 : -1} onClick={() => onChange("graph")}>Graph</button>
      <button ref={traceTab} role="tab" id="conversation-trace-tab" aria-controls="conversation-trace-view"
        aria-selected={view === "trace"} tabIndex={view === "trace" ? 0 : -1} onClick={() => onChange("trace")}>Trace{running && <i className="tab-live-dot" aria-hidden="true" />}</button>
      <span className="graph-count" role="presentation">{view === "graph" ? `${nodeCount} nodes` : `${stepCount} steps`}</span>
    </div>
    <div className="details-view" role="tabpanel" id="conversation-graph-view" aria-labelledby="conversation-graph-tab" tabIndex={0} hidden={view !== "graph"}>{graph}</div>
    <div className="details-view" role="tabpanel" id="conversation-trace-view" aria-labelledby="conversation-trace-tab" tabIndex={0} hidden={view !== "trace"}>{trace}</div>
  </section>;
}
