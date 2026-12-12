export const defaults = {
  chat_requests_per_minute: 10,
  browser_requests_per_hour: 30,
  browser_concurrency: 1,
  chat_global_concurrency: 4,
  contact_requests_per_hour: 3,
  run_timeout_seconds: 90,
  budget_daily_usd: 5,
  budget_monthly_usd: 25,
  circuit_failure_threshold: 3,
  circuit_cooldown_seconds: 60,
  circuit_max_cooldown_seconds: 300,
  billing_cooldown_seconds: 900,
};
export class Reject extends Error {
  constructor(code = "temporarily_unavailable", retry_after = 60, service) {
    super(code);
    this.code = code;
    this.retry_after = retry_after;
    this.service = service;
  }
}
export function policy(json = "{}") {
  const overrides = JSON.parse(json),
    result = { ...defaults, ...overrides };
  for (const key of Object.keys(overrides))
    if (!(key in defaults)) throw Error(`Unknown policy: ${key}`);
  for (const [key, value] of Object.entries(result))
    if (
      !Number.isFinite(value) ||
      value < 0 ||
      (!key.startsWith("budget_") && (!Number.isInteger(value) || value < 1))
    )
      throw Error(`Invalid policy: ${key}`);
  if (result.run_timeout_seconds > 110)
    throw Error("Run deadline must be at most 110 seconds");
  return result;
}
export function operate(
  state,
  action,
  data,
  cfg = defaults,
  now = Date.now() / 1000,
) {
  state.windows ??= {};
  state.leases ??= {};
  state.reservations ??= {};
  state.services ??= {};
  for (const name of ["windows", "leases", "reservations"])
    for (const [key, value] of Object.entries(state[name]))
      if (value.until <= now) delete state[name][key];
  const { windows, leases, reservations, services } = state;
  if (action === "admit") {
    const { kind, ip, visitor } = data;
    if (
      !["chat", "contact"].includes(kind) ||
      typeof ip !== "string" ||
      typeof visitor !== "string" ||
      ip.length > 128 ||
      visitor.length > 128
    )
      throw Error("Invalid identity");
    const checks =
      kind === "contact"
        ? [[`contact:${ip}`, 3600, cfg.contact_requests_per_hour]]
        : [
            [`ip:${ip}`, 60, cfg.chat_requests_per_minute],
            [`visitor:${visitor}`, 3600, cfg.browser_requests_per_hour],
          ];
    for (const [key] of checks)
      if (!windows[key] && Object.keys(windows).length >= 512)
        throw new Reject("busy", 60);
    for (const [key, , limit] of checks)
      if (windows[key]?.value >= limit)
        throw new Reject(
          "rate_limited",
          Math.max(1, Math.ceil(windows[key].until - now)),
        );
    if (
      kind === "chat" &&
      (Object.keys(leases).length >= cfg.chat_global_concurrency ||
        Object.values(leases).filter((v) => v.visitor === visitor).length >=
          cfg.browser_concurrency)
    )
      throw new Reject("busy", 5);
    for (const [key, seconds] of checks) {
      windows[key] ??= { value: 0, until: now + seconds };
      windows[key].value++;
    }
    if (kind === "contact") return { allowed: true };
    const lease_id = crypto.randomUUID();
    leases[lease_id] = {
      visitor,
      until: now + cfg.run_timeout_seconds + 30,
      claimed: false,
    };
    return { lease_id };
  }
  if (action === "claim") {
    const lease = leases[data.lease_id];
    if (!lease || lease.claimed) throw new Reject("invalid_admission", 1);
    lease.claimed = true;
    return {
      allowed: true,
      remaining_seconds: Math.max(0, Math.floor(lease.until - now - 30)),
    };
  }
  if (action === "release") {
    delete leases[data.lease_id];
    return { released: true };
  }
  if (action === "reserve") {
    if (!leases[data.lease_id]) throw new Reject("invalid_admission", 1);
    const amount = data.amount;
    if (!Number.isSafeInteger(amount) || amount < 0)
      throw Error("Invalid amount");
    const date = new Date(now * 1000).toISOString(),
      keys = [`day:${date.slice(0, 10)}`, `month:${date.slice(0, 7)}`];
    for (const [i, limit] of [
      cfg.budget_daily_usd,
      cfg.budget_monthly_usd,
    ].entries())
      if (limit && (windows[keys[i]]?.value || 0) + amount > limit * 1e6)
        throw new Reject("budget_exhausted", 3600);
    for (const key of keys) {
      windows[key] ??= { value: 0, until: now + 32 * 86400 };
      windows[key].value += amount;
    }
    const reservation_id = crypto.randomUUID();
    reservations[reservation_id] = { amount, keys, until: now + 32 * 86400 };
    return { reservation_id };
  }
  if (action === "settle") {
    const reservation = reservations[data.reservation_id];
    if (reservation && data.actual != null) {
      if (!Number.isSafeInteger(data.actual) || data.actual < 0)
        throw Error("Invalid usage");
      for (const key of reservation.keys)
        if (windows[key])
          windows[key].value += data.actual - reservation.amount;
    }
    delete reservations[data.reservation_id];
    return { settled: true };
  }
  if (action === "status") return { services: Object.values(services) };
  if (typeof data.service !== "string" || data.service.length > 100)
    throw Error("Invalid service");
  if (action === "reset") {
    delete services[data.service];
    return { reset: true };
  }
  const current = (services[data.service] ??= {
    service: data.service,
    state: "unknown",
    failures: 0,
    retry_at: 0,
    probe_until: 0,
  });
  if (action === "check") {
    if (
      current.state === "reconnect_required" ||
      current.retry_at > now ||
      current.probe_until > now
    )
      throw new Reject(
        current.code || "temporarily_unavailable",
        Math.max(
          1,
          Math.ceil(Math.max(current.retry_at, current.probe_until) - now),
        ),
        data.service,
      );
    if (current.state === "unavailable")
      current.probe_until = now + cfg.run_timeout_seconds;
    return {
      allowed: true,
      probe: ["unavailable", "degraded"].includes(current.state),
    };
  }
  if (action !== "report") throw Error("Unknown action");
  const previous = current.state,
    failure = data.failure;
  if (failure) {
    current.failures++;
    current.code = failure.code;
    const opened =
      [
        "rate_limited",
        "billing_unavailable",
        "reconnect_required",
        "configuration_error",
      ].includes(failure.code) ||
      current.failures >= cfg.circuit_failure_threshold ||
      previous === "unavailable";
    current.state =
      failure.code === "reconnect_required"
        ? "reconnect_required"
        : opened
          ? "unavailable"
          : "degraded";
    const cooldown = ["billing_unavailable", "configuration_error"].includes(
      failure.code,
    )
      ? cfg.billing_cooldown_seconds
      : Math.min(
          cfg.circuit_max_cooldown_seconds,
          cfg.circuit_cooldown_seconds *
            2 **
              Math.min(
                10,
                Math.max(0, current.failures - cfg.circuit_failure_threshold),
              ),
        );
    current.retry_at = opened
      ? now + Math.max(cooldown, failure.retry_after || 0)
      : 0;
  } else {
    Object.assign(current, { state: "healthy", failures: 0, retry_at: 0 });
    delete current.code;
  }
  current.probe_until = 0;
  current.updated_at = now;
  const transition =
    !["unavailable", "reconnect_required"].includes(previous) &&
    ["unavailable", "reconnect_required"].includes(current.state)
      ? "opened"
      : ["unavailable", "reconnect_required"].includes(previous) && !failure
        ? "recovered"
        : "";
  return { service: { ...current }, transition };
}
