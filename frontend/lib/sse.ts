import type { AgentEvent } from "./agent.ts";

function parseRecord(record: string): AgentEvent | null {
  const data = record.split(/\r?\n/).filter(line => line.startsWith("data:"))
    .map(line => line.slice(5).replace(/^ /, "")).join("\n");
  if (!data) return null;
  try {
    const event = JSON.parse(data);
    if (!event || typeof event.type !== "string") throw new Error();
    return event as AgentEvent;
  } catch { throw new Error("The response stream contained an invalid event. Please retry."); }
}

export async function* readEvents(stream: ReadableStream<Uint8Array>): AsyncGenerator<AgentEvent> {
  const reader = stream.getReader(), decoder = new TextDecoder();
  let buffer = "", complete = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      if (buffer.length > 1_000_000) throw new Error("The response stream exceeded its size limit.");
      let boundary: RegExpExecArray | null;
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const event = parseRecord(buffer.slice(0, boundary.index));
        buffer = buffer.slice(boundary.index + boundary[0].length);
        if (event) yield event;
      }
      if (done) {
        complete = true;
        if (buffer.trim()) { const event = parseRecord(buffer); if (event) yield event; }
        return;
      }
    }
  } finally {
    if (!complete) await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
