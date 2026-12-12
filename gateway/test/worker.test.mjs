import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { unstable_dev } from "wrangler";
import { sign, verify } from "../src/auth.mjs";

test("real Worker/DO protects RPC, signs origin calls, streams and persists shared limits", async () => {
  const secret = "local-test-secret-with-at-least-thirty-two-characters";
  let calls = 0;
  const origin = createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    assert.ok(
      await verify(
        secret,
        request.method,
        request.url,
        body,
        new Headers(request.headers),
      ),
    );
    calls++;
    response.writeHead(200, { "Content-Type": "text/event-stream" });
    response.write('data: {"type":"text","delta":"hello"}\n\n');
    response.end('data: {"type":"done"}\n\n');
  });
  await new Promise((resolve) => origin.listen(0, "127.0.0.1", resolve));
  let worker;
  try {
    worker = await unstable_dev("src/index.ts", {
      local: true,
      persist: false,
      logLevel: "error",
      vars: {
        ORIGIN_URL: `http://127.0.0.1:${origin.address().port}`,
        GATEWAY_SHARED_SECRET: secret,
        ALLOWED_ORIGINS: "https://aditya.tapshalkar.com",
        POLICY_JSON: JSON.stringify({ chat_global_concurrency: 1 }),
      },
      experimental: { disableExperimentalWarning: true },
    });
    assert.equal(
      (await worker.fetch("/internal/status", { method: "POST", body: "{}" }))
        .status,
      403,
    );
    assert.equal(
      (
        await worker.fetch("/api/chat", {
          method: "POST",
          headers: { Origin: "https://evil.example" },
          body: "{}",
        })
      ).status,
      403,
    );
    const first = await worker.fetch("/api/chat", {
      method: "POST",
      headers: { Origin: "https://aditya.tapshalkar.com" },
      body: "{}",
    });
    assert.equal(first.status, 200);
    assert.match(await first.text(), /hello/);
    assert.match(first.headers.get("Set-Cookie"), /HttpOnly/);
    const blocked = await worker.fetch("/api/chat", {
      method: "POST",
      body: "{}",
    });
    assert.equal(blocked.status, 429);
    assert.equal((await blocked.json()).code, "busy");
    assert.equal(calls, 1);
    const headers = await sign(secret, "POST", "/internal/status", "{}");
    assert.equal(
      (
        await worker.fetch("/internal/status", {
          method: "POST",
          body: "{}",
          headers,
        })
      ).status,
      200,
    );
  } finally {
    await worker?.stop();
    origin.closeAllConnections();
    await new Promise((resolve) => origin.close(resolve));
  }
});
