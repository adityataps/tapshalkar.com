"use client";

import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import { useEffect, useMemo, useRef, useState } from "react";
import { DOMAIN_COLORS, nodeService, type ServiceStatus, type ConversationGraph, type GraphNode, type Span } from "@/lib/agent";
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { forceX, forceY, forceCollide } = require("d3-force-3d");

interface VisualNode extends GraphNode { x: number; y: number; fx?: number; fy?: number; appearedAt?: number; paintedAt?: number; opacity?: number }
interface VisualLink { id: string; relation: string; source: string | VisualNode; target: string | VisualNode;
  appearedAt?: number; paintedAt?: number; color?: number[]; width?: number }
const endpoint = (value: string | VisualNode) => typeof value === "string" ? value : value.id;
const hash = (value: string) => [...value].reduce((h, char) => (h * 31 + char.charCodeAt(0)) >>> 0, 7);

// D3 owns these mutable simulation objects; React owns only the graph metadata.
function createLayout() {
  const nodeCache = new Map<string, VisualNode>();
  const linkCache = new Map<string, VisualLink>();
  return (graph: ConversationGraph) => {
    const positions = new Map<string, { x: number; y: number }>();
    positions.set("agent:aditya", { x: 0, y: 0 });
    const tools = graph.nodes.filter(n => n.kind === "tool");
    tools.forEach((node, index) => {
      const angle = index * Math.PI * 2 / Math.max(1, tools.length) - Math.PI / 2;
      positions.set(node.id, { x: Math.cos(angle) * 158, y: Math.sin(angle) * 158 });
    });
    const nodes = graph.nodes.map(node => {
      const cached = nodeCache.get(node.id);
      if (cached) {
        Object.assign(cached, node);
        positions.set(node.id, { x: cached.x, y: cached.y });
        return cached;
      }
      let position = positions.get(node.id);
      if (!position) {
        const relatedEdge = graph.edges.find(edge => edge.target === node.id && positions.has(edge.source));
        const source = node.source_ids?.map(id => positions.get(id)).find(Boolean)
          ?? (relatedEdge ? positions.get(relatedEdge.source) : undefined);
        const angle = hash(node.id) % 628 / 100;
        const radius = source ? 65 + hash(node.id) % 30 : 240 + hash(node.id) % 45;
        position = { x: (source?.x ?? 0) + Math.cos(angle) * radius, y: (source?.y ?? 0) + Math.sin(angle) * radius };
        positions.set(node.id, position);
      }
      const visual = { ...node, ...position } as VisualNode;
      nodeCache.set(node.id, visual);
      return visual;
    });
    const ids = new Set(nodes.map(n => n.id));
    for (const id of nodeCache.keys()) if (!ids.has(id)) nodeCache.delete(id);
    const links = graph.edges.filter(e => ids.has(e.source) && ids.has(e.target)).map(edge => {
      const cached = linkCache.get(edge.id);
      if (cached && endpoint(cached.source) === edge.source && endpoint(cached.target) === edge.target) {
        cached.relation = edge.relation; return cached;
      }
      const link = { ...edge }; linkCache.set(edge.id, link); return link;
    });
    const edgeIds = new Set(links.map(link => link.id));
    for (const id of linkCache.keys()) if (!edgeIds.has(id)) linkCache.delete(id);
    return { nodes, links };
  };
}

const rgb = (hex: string) => [1, 3, 5].map(start => parseInt(hex.slice(start, start + 2), 16));
const enter = (elapsed: number) => 1 - Math.pow(1 - Math.min(1, elapsed / 360), 3);
function linkAppearance(link: VisualLink, color: string, width: number, animate: boolean) {
  const now = performance.now(), target = rgb(color);
  link.appearedAt ??= now;
  const blend = animate ? 1 - Math.exp(-Math.min(64, now - (link.paintedAt ?? now - 16)) / 70) : 1;
  link.color = (link.color ?? rgb("#303034")).map((value, index) => value + (target[index] - value) * blend);
  link.width = (link.width ?? 0.8) + (width - (link.width ?? 0.8)) * blend;
  link.paintedAt = now;
  return { color: `rgba(${link.color.map(Math.round).join(",")},${animate ? enter(now - link.appearedAt) : 1})`, width: link.width };
}

interface Props {
  services?: ServiceStatus[]; graph: ConversationGraph; spans: Span[]; focusedSpan: Span | null;
  selectedNodeId: string | null; onSelectNode: (node: GraphNode) => void;
  onHoverEdge: (edgeId: string | null) => void;
  onSelectEdge: (edgeId: string) => void; active: boolean;
}

export default function TopologyCanvas({ services = [], graph, spans, focusedSpan, selectedNodeId, onSelectNode, onHoverEdge, onSelectEdge, active }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const graphRef = useRef<ForceGraphMethods<VisualNode, VisualLink> | undefined>(undefined);
  const fittedLayout = useRef("");
  const [size, setSize] = useState({ width: 480, height: 460 });
  const [hoverNode, setHoverNode] = useState<string | null>(null);
  const reconcileLayout = useMemo(() => createLayout(), []);
  const [reducedMotion] = useState(() => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  useEffect(() => {
    if (!container.current) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0 && entry.contentRect.height > 0) setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const canvas = graphRef.current;
    if (!canvas) return;
    canvas.d3Force("x", forceX(0).strength(0.075));
    canvas.d3Force("y", forceY(0).strength(0.075));
    canvas.d3Force("charge")?.strength(-75);
    canvas.d3Force("collide", forceCollide(14));
    canvas.d3ReheatSimulation();
  }, [size.width]);

  useEffect(() => {
    if (active) graphRef.current?.resumeAnimation(); else graphRef.current?.pauseAnimation();
  }, [active]);

  const data = useMemo(() => reconcileLayout(graph), [graph, reconcileLayout]);
  const layoutKey = graph.nodes.map(node => node.id).sort().join("|");

  useEffect(() => {
    const key = `${layoutKey}:${size.width}:${size.height}`;
    if (!active || !layoutKey || fittedLayout.current === key) return;
    const timeout = setTimeout(() => {
      graphRef.current?.zoomToFit(reducedMotion ? 0 : 500, 60); fittedLayout.current = key;
    }, 100);
    return () => clearTimeout(timeout);
  }, [layoutKey, size.width, size.height, reducedMotion, active]);

  const runningEdges = new Set(spans.filter(s => s.status === "running").map(s => s.edge_id));
  const usedEdges = new Set(spans.map(s => s.edge_id));
  const focusedNodes = new Set([focusedSpan?.node_id, ...(focusedSpan?.node_ids ?? [])]);
  if (focusedSpan) {
    const evidence = new Set([focusedSpan.id, ...focusedNodes]);
    let changed = true;
    while (changed) {
      changed = false;
      for (const node of graph.nodes) if (!evidence.has(node.id) && node.source_ids?.some(id => evidence.has(id))) {
        evidence.add(node.id); focusedNodes.add(node.id); changed = true;
      }
    }
  }
  const emphasis = (link: VisualLink) => link.id === focusedSpan?.edge_id || focusedNodes.has(endpoint(link.source)) && focusedNodes.has(endpoint(link.target))
    || !!hoverNode && [endpoint(link.source), endpoint(link.target)].includes(hoverNode);
  const style = (link: VisualLink) => linkAppearance(link,
    emphasis(link) || runningEdges.has(link.id) ? "#ef4444" : usedEdges.has(link.id) ? "#66504d" : "#303034",
    emphasis(link) ? 2.4 : runningEdges.has(link.id) ? 1.8 : 0.8, !reducedMotion);

  return <div className="topology-canvas" ref={container}>
    <ForceGraph2D<VisualNode, VisualLink>
      ref={graphRef} width={size.width} height={size.height} graphData={data}
      backgroundColor="#0d0d0d" nodeLabel={node => {
        const label = document.createElement("div");
        label.className = "graph-node-label";
        const kind = document.createElement("span");
        kind.className = "graph-tooltip-kind";
        kind.style.color = DOMAIN_COLORS[node.domain ?? "general"];
        kind.textContent = node.kind;
        const title = document.createElement("strong");
        title.textContent = node.label;
        label.append(kind, title);
        if (node.description) {
          const description = document.createElement("span");
          description.className = "graph-tooltip-description";
          description.textContent = node.description;
          label.append(description);
        }
        if (node.kind === "agent" || node.kind === "tool") {
          const status = nodeService(node, services), state = document.createElement("span");
          state.className = `graph-tooltip-status service-state ${status?.state ?? "unknown"}`;
          state.textContent = status ? status.state.replaceAll("_", " ") + (status.retry_at ? ` · Next check after ${new Date(status.retry_at * 1000).toLocaleTimeString()}` : "") : node.available === false ? "Not connected" : "Not checked yet";
          label.append(state);
        }
        return label.outerHTML;
      }} linkLabel={() => ""}
      enableNodeDrag nodeRelSize={5} minZoom={0.35} maxZoom={4}
      warmupTicks={reducedMotion ? 300 : 0} cooldownTicks={reducedMotion ? 0 : Infinity}
      cooldownTime={Infinity} d3AlphaMin={0.001}
      d3VelocityDecay={0.32} autoPauseRedraw={reducedMotion}
      onNodeClick={onSelectNode} onNodeHover={node => setHoverNode(node?.id ?? null)}
      onNodeDrag={() => graphRef.current?.d3ReheatSimulation()}
      onNodeDragEnd={() => graphRef.current?.d3ReheatSimulation()}
      onLinkHover={link => onHoverEdge(link?.id ?? null)}
      onLinkClick={link => onSelectEdge(link.id)}
      linkColor={link => style(link).color}
      linkWidth={link => style(link).width}
      linkLineDash={link => link.relation === "can_use" ? null : [9, 5]}
      linkCanvasObjectMode={link => link.relation === "can_use" ? "after" : "replace"}
      linkCanvasObject={(link, ctx, scale) => {
        if (link.relation === "can_use" || typeof link.source === "string" || typeof link.target === "string") return;
        const appearance = style(link);
        ctx.save(); ctx.beginPath();
        ctx.moveTo(link.source.x, link.source.y); ctx.lineTo(link.target.x, link.target.y);
        ctx.strokeStyle = appearance.color; ctx.lineWidth = appearance.width / scale;
        ctx.setLineDash([9 / scale, 5 / scale]); ctx.lineCap = "butt";
        // Positive offset moves the visible dashes from retained evidence back to its producer.
        ctx.lineDashOffset = reducedMotion ? 0 : performance.now() * 0.006 / scale;
        ctx.stroke(); ctx.restore();
      }}
      linkDirectionalParticles={link => !reducedMotion && runningEdges.has(link.id) ? 3 : 0}
      linkDirectionalParticleWidth={2} linkDirectionalParticleColor={() => "#ef4444"}
      nodeCanvasObject={(node, ctx, scale) => {
        const focused = node.id === selectedNodeId || node.id === hoverNode || focusedNodes.has(node.id);
        const color = DOMAIN_COLORS[node.domain ?? "general"];
        const now = performance.now(); node.appearedAt ??= now;
        const reveal = reducedMotion ? 1 : enter(now - node.appearedAt);
        const radius = 5 / scale * (0.85 + 0.15 * reveal);
        const health = nodeService(node, services);
        const unhealthy = health && ["unavailable", "reconnect_required"].includes(health.state);
        const targetOpacity = node.available === false || unhealthy ? 0.35 : focusedSpan && !focused ? 0.42 : 1;
        const blend = reducedMotion ? 1 : 1 - Math.exp(-Math.min(64, now - (node.paintedAt ?? now - 16)) / 70);
        node.opacity = (node.opacity ?? targetOpacity) + (targetOpacity - (node.opacity ?? targetOpacity)) * blend;
        node.paintedAt = now;
        ctx.save();
        ctx.globalAlpha = node.opacity * reveal;
        ctx.beginPath();
        ctx.arc(node.x, node.y, radius, 0, Math.PI * 2);
        ctx.fillStyle = color; ctx.fill();
        if (health?.state === "degraded" || unhealthy) {
          ctx.beginPath(); ctx.arc(node.x, node.y, radius + 2 / scale, 0, Math.PI * 2);
          ctx.strokeStyle = "#c99c68"; ctx.lineWidth = 1 / scale; ctx.stroke();
        }
        if (node.id === selectedNodeId || focusedNodes.has(node.id)) {
          ctx.beginPath(); ctx.arc(node.x, node.y, radius + 2.5 / scale, 0, Math.PI * 2);
          ctx.strokeStyle = node.id === selectedNodeId ? "#22d3ee" : "#ef4444";
          ctx.lineWidth = 1.5 / scale; ctx.stroke();
        }
        ctx.restore();
      }}
      nodePointerAreaPaint={(node, color, ctx, scale) => { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(node.x, node.y, 14 / scale, 0, Math.PI * 2); ctx.fill(); }}
    />
    <button className="graph-fit subtle-button" onClick={() => graphRef.current?.zoomToFit(reducedMotion ? 0 : 300, 60)} aria-label="Fit all graph nodes">Fit view</button>
    {!graph.nodes.length && <div className="graph-empty">The tool topology will appear when the backend connects.</div>}
  </div>;
}
