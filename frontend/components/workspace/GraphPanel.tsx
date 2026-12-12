"use client";

import dynamic from "next/dynamic";
import { DOMAIN_COLORS, nodeService, type ServiceStatus, type ConversationGraph, type GraphNode, type Span } from "@/lib/agent";

const TopologyCanvas = dynamic(() => import("./TopologyCanvas"), { ssr: false,
  loading: () => <div className="topology-canvas graph-loading">Loading the graph…</div> });

interface Props {
  services?: ServiceStatus[]; graph: ConversationGraph; spans: Span[]; focusedSpan: Span | null; selectedNode: GraphNode | null;
  onSelectNode: (node: GraphNode | null) => void; onForget: (node: GraphNode) => void;
  onHoverEdge: (edgeId: string | null) => void;
  onSelectEdge: (edgeId: string) => void; active: boolean; onExpand?: (node: GraphNode) => void;
}

export default function GraphPanel({ services = [], graph, spans, focusedSpan, selectedNode, onSelectNode, onForget, onHoverEdge, onSelectEdge, active, onExpand }: Props) {
  const selectedService = selectedNode ? nodeService(selectedNode, services) : undefined;
  const domains = [...new Set(graph.nodes.filter(n => n.kind === "tool").map(n => n.domain ?? "general"))];
  return <section className="graph-panel" aria-label="Agent tools and conversation memory">
    <TopologyCanvas services={services} graph={graph} spans={spans} focusedSpan={focusedSpan} selectedNodeId={selectedNode?.id ?? null}
      onSelectNode={onSelectNode} onHoverEdge={onHoverEdge} onSelectEdge={onSelectEdge} active={active} />
    <div className="graph-legend">{domains.map(domain => <span key={domain}><i style={{ background: DOMAIN_COLORS[domain] }} />{domain}</span>)}</div>
    <div className="graph-help">Hover for labels; drag to rearrange. Select a connection to inspect its recorded calls.</div>
    {selectedNode && <div className="node-inspector" key={selectedNode.id}>
      <div className="inspector-heading"><span className="node-kind">{selectedNode.kind}{selectedNode.scope === "browser" ? " · saved across conversations" : ""}</span>
        <button className="subtle-button" onClick={() => onSelectNode(null)} aria-label="Close node details">Close</button></div>
      <h3>{selectedNode.label}</h3>
      {selectedNode.provider && <p className="node-provider">{selectedNode.provider}{selectedNode.available === false ? " · unavailable" : ""}</p>}
      {selectedService && <p className={`service-state ${selectedService.state}`}>{selectedService.state.replaceAll("_", " ")}{selectedService.retry_at ? ` · Next check after ${new Date(selectedService.retry_at * 1000).toLocaleTimeString()}` : ""}</p>}
      {selectedNode.description && <p className="node-description">{selectedNode.description}</p>}
      {selectedNode.observed_at && <p className="metadata">Observed {new Date(selectedNode.observed_at).toLocaleString()}</p>}
      {selectedNode.expires_at && <p className="metadata">Valid until {new Date(selectedNode.expires_at).toLocaleString()}</p>}
      {selectedNode.source_ids?.length ? <p className="metadata">{selectedNode.source_ids.length} source reference{selectedNode.source_ids.length === 1 ? "" : "s"}</p> : null}
      {selectedNode.url && <a className="source-link" href={selectedNode.url} target="_blank" rel="noreferrer">Open original source</a>}
      {selectedNode.kind === "observation" && onExpand && <button className="expand-node-button" onClick={() => onExpand(selectedNode)}>Expand into connected nodes</button>}
      {selectedNode.scope !== "application" && <button className="forget-button" onClick={() => onForget(selectedNode)}>
        {selectedNode.scope === "browser" ? "Forget this preference everywhere" : "Remove from this conversation"}</button>}
    </div>}
    <details className="node-browser"><summary>Browse nodes with your keyboard</summary><div>
      {graph.nodes.map(node => <button key={node.id} onClick={() => onSelectNode(node)} aria-pressed={selectedNode?.id === node.id}>
        <i style={{ background: DOMAIN_COLORS[node.domain ?? "general"] }} />{node.label}<span>{node.kind}</span></button>)}
    </div></details>
  </section>;
}
