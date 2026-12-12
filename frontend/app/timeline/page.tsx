"use client";

import { useCallback, useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { apiUrl } from "@/lib/agent";

interface Entry { id: string; category: string; title: string; organization: string; dates: string;
  start: string | null; end: string | null; is_current: boolean; description: string; tags: string[]; url: string; source: string }
interface Timeline { entries: Entry[]; warnings: string[]; sources: { source: string; source_commit: string; observed_at: string; cache_status: string }[] }
const categoryName = (category: string) => ({ experience: "Experience", education: "Education", research: "Research", project: "Projects", milestone: "Milestones" }[category] ?? category);
function dateLabel(value: string | null) {
  if (!value) return "";
  if (value.length === 4) return value;
  const date = new Date(`${value.slice(0, 7)}-01T12:00:00Z`);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
}
async function fetchTimeline(signal?: AbortSignal): Promise<Timeline> {
  const response = await fetch(apiUrl("timeline"), { signal, credentials: "include" });
  if (!response.ok) throw new Error();
  return response.json();
}

export default function TimelinePage() {
  const [data, setData] = useState<Timeline | null>(null), [error, setError] = useState("");
  const [category, setCategory] = useState("all");
  const receive = useCallback((value: Timeline) => { setData(value); setError(""); }, []);
  const failed = useCallback((error: unknown) => {
    if (!(error instanceof Error && error.name === "AbortError")) setError("The timeline couldn't load. Please try again.");
  }, []);
  useEffect(() => { const controller = new AbortController(); void fetchTimeline(controller.signal).then(receive).catch(failed);
    return () => controller.abort(); }, [receive, failed]);
  const categories = [...new Set(data?.entries.map(entry => entry.category) ?? [])];
  const entries = data?.entries.filter(entry => category === "all" || entry.category === category) ?? [];
  return <div className="timeline-page"><header className="timeline-intro"><h1>A little history.</h1>
    <p>Work, education, and a few things built along the way.</p></header>
    {error && <p className="inline-notice error" role="status">{error} <button onClick={() => void fetchTimeline().then(receive).catch(failed)}>Retry</button></p>}
    {!data && !error && <p className="timeline-loading" role="status">Reading the latest timeline…</p>}
    {data && <><nav className="timeline-filters" aria-label="Timeline categories">{["all", ...categories].map(value =>
      <button key={value} onClick={() => setCategory(value)} aria-pressed={category === value}>{value === "all" ? "Everything" : categoryName(value)}</button>)}</nav>
      {data.warnings.map(warning => <p className="inline-notice" key={warning}>{warning}</p>)}
      <div className="timeline-entries">{data.entries.map(entry => {
        const filtered = category !== "all" && entry.category !== category;
        return <div className={`timeline-slot${filtered ? " is-filtered" : ""}`} key={entry.id} aria-hidden={filtered} inert={filtered}>
          <div className="timeline-slot-content"><article className="timeline-entry">
        <div className="timeline-date"><span>{entry.is_current ? "Now" : (entry.end ?? entry.start)?.slice(0, 4) ?? "Undated"}</span><small>{categoryName(entry.category)}</small></div>
        <div className="timeline-content"><p className="entry-dates">{entry.dates || [dateLabel(entry.start), entry.is_current ? "Present" : dateLabel(entry.end)].filter(Boolean).filter((v, i, a) => i === 0 || v !== a[0]).join(" – ")}</p>
          <h2>{entry.title}</h2>{entry.organization && <p className="entry-organization">{entry.organization}</p>}
          {entry.description && <details><summary>Read more</summary><div className="message-markdown"><ReactMarkdown>{entry.description}</ReactMarkdown></div></details>}
          <div className="entry-footer"><div>{entry.tags.map(tag => <span key={tag}>{tag}</span>)}</div><a href={entry.url} target="_blank" rel="noreferrer">{entry.source === "resume" ? "Resume source" : "Project source"}</a></div>
        </div></article></div></div>;
      })}</div>
      {!entries.length && <p>No entries in this category yet.</p>}
      <footer className="timeline-provenance"><p>Education and experience come from my resume repository. Other entries live with this website.</p>
        {data.sources.map(source => <span key={source.source}>{source.source.split("/")[1]} · {source.source_commit.slice(0, 7)}{source.cache_status === "stale" ? " · last available version" : ""}</span>)}</footer>
    </>}
  </div>;
}
