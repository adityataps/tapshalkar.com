import test from "node:test";
import assert from "node:assert/strict";
import { operate, defaults, Reject } from "../src/controls.mjs";
import { sign, verify } from "../src/auth.mjs";

test("an IP can make 30 requests per minute and is admitted after the window resets", () => {
  const state = {};
  const request = (visitor, now) =>
    operate(state, "admit", { kind: "chat", ip: "shared-ip", visitor }, defaults, now);
  for (let i = 0; i < 30; i++) {
    const lease = request(`visitor-${i}`, 1000);
    operate(state, "release", lease, defaults, 1000);
  }
  assert.throws(() => request("visitor-31", 1000), error => error.code === "rate_limited");
  assert.ok(request("visitor-31", 1061).lease_id);
});

test("admissions, claims and expiry coordinate independent callers", () => {
  const state = {},
    policy = { ...defaults, chat_global_concurrency: 1 };
  const first = operate(
    state,
    "admit",
    { kind: "chat", ip: "a", visitor: "a" },
    policy,
    1000,
  );
  assert.throws(
    () =>
      operate(
        state,
        "admit",
        { kind: "chat", ip: "b", visitor: "b" },
        policy,
        1000,
      ),
    Reject,
  );
  operate(state, "claim", first, policy, 1000);
  assert.throws(() => operate(state, "claim", first, policy, 1000), Reject);
  assert.ok(
    operate(
      state,
      "admit",
      { kind: "chat", ip: "b", visitor: "b" },
      policy,
      1121,
    ).lease_id,
  );
});
test("budget reservation holds on unknown usage and settlement is idempotent", () => {
  const state = {},
    policy = { ...defaults, budget_daily_usd: 0.01, budget_monthly_usd: 1 };
  const lease = operate(
    state,
    "admit",
    { kind: "chat", ip: "a", visitor: "a" },
    policy,
    1000,
  );
  const reservation = operate(
    state,
    "reserve",
    { ...lease, amount: 8000 },
    policy,
    1000,
  );
  assert.throws(
    () => operate(state, "reserve", { ...lease, amount: 8000 }, policy, 1000),
    Reject,
  );
  operate(state, "settle", { ...reservation, actual: null }, policy, 1000);
  operate(state, "settle", { ...reservation, actual: 0 }, policy, 1000);
  assert.throws(
    () => operate(state, "reserve", { ...lease, amount: 3000 }, policy, 1000),
    Reject,
  );
});
test("circuit cooldown admits one probe and deduplicates incident transitions", () => {
  const state = {},
    failure = { code: "temporarily_unavailable", retryable: true };
  for (let i = 0; i < 3; i++)
    operate(state, "report", { service: "Spotify", failure }, defaults, 1000);
  assert.throws(
    () => operate(state, "check", { service: "Spotify" }, defaults, 1000),
    Reject,
  );
  operate(state, "check", { service: "Spotify" }, defaults, 1061);
  assert.throws(
    () => operate(state, "check", { service: "Spotify" }, defaults, 1061),
    Reject,
  );
  assert.equal(
    operate(state, "report", { service: "Spotify" }, defaults, 1062).transition,
    "recovered",
  );
});
test("gateway HMAC binds request body and lease", async () => {
  const headers = await sign(
    "secret",
    "POST",
    "/api/chat",
    "hello",
    { lease: "l", visitor: "v", ip: "ip" },
    1000,
  );
  assert.ok(
    await verify("secret", "POST", "/api/chat", "hello", headers, 1000),
  );
  assert.equal(
    await verify("secret", "POST", "/api/chat", "other", headers, 1000),
    false,
  );
  const changed = new Headers(headers);
  changed.set("x-gateway-lease", "other");
  assert.equal(
    await verify("secret", "POST", "/api/chat", "hello", changed, 1000),
    false,
  );
  assert.equal(
    await verify("secret", "POST", "/api/chat", "hello", headers, 1100),
    false,
  );
});
