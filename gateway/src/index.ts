import { DurableObject } from "cloudflare:workers";
import { operate, policy, Reject } from "./controls.mjs";
import { mac, sign, verify } from "./auth.mjs";
interface Env {
  CONTROLS: DurableObjectNamespace;
  ORIGIN_URL: string;
  GATEWAY_SHARED_SECRET: string;
  POLICY_JSON?: string;
  ALLOWED_ORIGINS: string;
}
const actions = new Set([
  "admit",
  "claim",
  "release",
  "reserve",
  "settle",
  "check",
  "report",
  "status",
  "reset",
]);
export class Controls extends DurableObject<Env> {
  async fetch(request: Request) {
    try {
      const { action, data } = await request.json<{
        action: string;
        data: Record<string, unknown>;
      }>();
      if (!actions.has(action))
        return Response.json({ code: "invalid_request" }, { status: 400 });
      const cfg = policy(this.env.POLICY_JSON);
      const result = await this.ctx.storage.transaction(async (transaction) => {
        const state =
          (await transaction.get<Record<string, unknown>>("controls")) ?? {};
        const result = operate(state, action, data, cfg);
        await transaction.put("controls", state);
        return result;
      });
      return Response.json(result);
    } catch (error) {
      if (error instanceof Reject)
        return Response.json(
          {
            code: error.code,
            retry_after: error.retry_after,
            service: error.service,
          },
          { status: error.code === "invalid_admission" ? 403 : 429 },
        );
      return Response.json(
        { code: "temporarily_unavailable", retry_after: 30 },
        { status: 503 },
      );
    }
  }
}
async function bodyBytes(request: Request) {
  const reader = request.body?.getReader();
  if (!reader) return new Uint8Array();
  const chunks: Uint8Array[] = [];
  let length = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    length += value.length;
    if (length > 512000) {
      await reader.cancel();
      throw new Reject("request_too_large", 0);
    }
    chunks.push(value);
  }
  const body = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.length;
  }
  return body;
}
export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url),
      path = url.pathname + url.search,
      origin = request.headers.get("Origin") || "";
    const allowed = env.ALLOWED_ORIGINS.split(",").map((s) => s.trim());
    const cors = (response: Response) => {
      const headers = new Headers(response.headers);
      headers.set("Cache-Control", "no-store");
      headers.set("Vary", "Origin");
      if (allowed.includes(origin)) {
        headers.set("Access-Control-Allow-Origin", origin);
        headers.set("Access-Control-Allow-Credentials", "true");
      }
      return new Response(response.body, { status: response.status, headers });
    };
    const rpc = async (action: string, data: unknown) =>
      env.CONTROLS.get(env.CONTROLS.idFromName("portfolio")).fetch(
        "https://controls/",
        { method: "POST", body: JSON.stringify({ action, data }) },
      );
    let lease = "";
    try {
      if (!env.GATEWAY_SHARED_SECRET || env.GATEWAY_SHARED_SECRET.length < 32)
        throw new Reject("configuration_error", 60);
      if (url.pathname.startsWith("/internal/")) {
        const body = await bodyBytes(request),
          action = url.pathname.slice("/internal/".length);
        if (
          request.method !== "POST" ||
          !actions.has(action) ||
          !(await verify(
            env.GATEWAY_SHARED_SECRET,
            request.method,
            path,
            body,
            request.headers,
          ))
        )
          return new Response("Forbidden", { status: 403 });
        return await rpc(action, JSON.parse(new TextDecoder().decode(body)));
      }
      if (origin && !allowed.includes(origin))
        return new Response("Forbidden", { status: 403 });
      const expected = {
        "/api/chat": "POST",
        "/api/contact": "POST",
        "/api/topology": "GET",
        "/api/timeline": "GET",
        "/api/status": "GET",
        "/health": "GET",
      }[url.pathname];
      if (!expected) return cors(new Response("Not found", { status: 404 }));
      if (request.method === "OPTIONS")
        return cors(
          new Response(null, {
            status: 204,
            headers: {
              "Access-Control-Allow-Methods": "GET, POST",
              "Access-Control-Allow-Headers": "Content-Type",
            },
          }),
        );
      if (request.method !== expected)
        return cors(new Response("Method not allowed", { status: 405 }));
      const body = await bodyBytes(request);
      const cookie =
        request.headers
          .get("Cookie")
          ?.split(";")
          .map((s) => s.trim())
          .find((s) => s.startsWith("portfolio_visitor="))
          ?.slice(18) || "";
      const [id, signature] = cookie.split(".");
      const visitor =
        id &&
        /^[a-f0-9-]{36}$/.test(id) &&
        signature === (await mac(env.GATEWAY_SHARED_SECRET, `visitor:${id}`))
          ? id
          : crypto.randomUUID();
      const ip = await mac(
        env.GATEWAY_SHARED_SECRET,
        `${new Date().toISOString().slice(0, 10)}:${request.headers.get("CF-Connecting-IP") || "unknown"}`,
      );
      if (expected === "POST") {
        const admission = await rpc("admit", {
          kind: url.pathname === "/api/chat" ? "chat" : "contact",
          visitor,
          ip,
        });
        if (!admission.ok) return cors(admission);
        lease = (await admission.json<{ lease_id?: string }>()).lease_id || "";
      }
      const headers = await sign(
        env.GATEWAY_SHARED_SECRET,
        request.method,
        path,
        body,
        { lease, visitor, ip },
      );
      if (request.headers.has("Content-Type"))
        headers.set("Content-Type", request.headers.get("Content-Type")!);
      const upstream = await fetch(env.ORIGIN_URL.replace(/\/$/, "") + path, {
        method: request.method,
        headers,
        body: request.method === "POST" ? body : undefined,
        signal: request.signal,
        redirect: "manual",
      });
      if (!upstream.ok && lease) await rpc("release", { lease_id: lease });
      const result = cors(upstream);
      result.headers.set(
        "Set-Cookie",
        `portfolio_visitor=${visitor}.${await mac(env.GATEWAY_SHARED_SECRET, `visitor:${visitor}`)}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=2592000`,
      );
      return result;
    } catch (error) {
      if (lease) await rpc("release", { lease_id: lease }).catch(() => {});
      const failure = error instanceof Reject ? error : new Reject();
      return cors(
        Response.json(
          { code: failure.code, retry_after: failure.retry_after },
          {
            status: failure.code === "request_too_large" ? 413 : 503,
            headers: { "Retry-After": String(failure.retry_after) },
          },
        ),
      );
    }
  },
};
