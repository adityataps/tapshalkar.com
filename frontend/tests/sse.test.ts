import test from "node:test";
import assert from "node:assert/strict";
import { readEvents } from "../lib/sse.ts";

test("SSE framing preserves split JSON, CRLF, and split UTF-8 characters", async () => {
  const bytes = new TextEncoder().encode(': heartbeat\r\n\r\ndata: {"type":"text","delta":"café"}\r\n\r\ndata: {"type":"done","status":"success"}\n\n');
  const stream = new ReadableStream<Uint8Array>({ start(controller) {
    for (let i = 0; i < bytes.length; i++) controller.enqueue(bytes.slice(i, i + 1));
    controller.close();
  } });
  const events = [];
  for await (const event of readEvents(stream)) events.push(event);
  assert.deepEqual(events, [{ type: "text", delta: "café" }, { type: "done", status: "success" }]);
});

test("malformed stream records report an error instead of losing response text", async () => {
  const stream = new ReadableStream<Uint8Array>({ start(controller) {
    controller.enqueue(new TextEncoder().encode("data: {broken}\n\n")); controller.close();
  } });
  await assert.rejects(async () => { for await (const event of readEvents(stream)) void event; }, /stream/i);
});
