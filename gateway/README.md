# Portfolio API gateway

Cloudflare Worker forwards a bounded allowlist to Cloud Run without buffering SSE.
A single SQLite Durable Object coordinates counters, active leases, USD reservations
and sanitized provider health across Cloud Run instances. It stores no transcript,
graph, preference or raw IP. IP keys are HMAC hashes rotated daily. Signed HttpOnly
visitor cookies supplement IP limits; they are not an authentication boundary.

`npm ci && npm run check && npm test && npm run dry-run` runs pure policy tests and a
real local Worker/Durable Object integration test. Tests make no paid provider calls.

## Configuration

Edit `wrangler.jsonc`: origin URL, allowed frontend origins and custom API hostname.
`POLICY_JSON` overrides any field in `src/controls.mjs`'s exported `defaults`:

```json
{"chat_requests_per_minute":10,"browser_requests_per_hour":30,"browser_concurrency":1,"chat_global_concurrency":4,"contact_requests_per_hour":3,"run_timeout_seconds":90,"budget_daily_usd":5,"budget_monthly_usd":25,"circuit_failure_threshold":3,"circuit_cooldown_seconds":60,"circuit_max_cooldown_seconds":300,"billing_cooldown_seconds":900}
```

USD budgets reset on UTC calendar boundaries. Zero disables a particular monetary
limit. Token limits/timeouts/prices/fallback models live on the backend; no model IDs
or prices are embedded in the gateway. `claim` returns the remaining admission deadline
so a backend cannot outlive its concurrency lease even when settings differ.

Reservations are charged before each paid attempt. Verified actual usage reconciles
once; missing usage remains conservatively charged, including after cancellation.
No automatic refund occurs on a crashed request. Concurrency leases expire after the
run deadline plus a cleanup allowance. Counter cardinality is bounded; excess new
identities receive a temporary busy response. Failed admission RPCs fail closed.

## Staged deployment

1. Provision `gateway-shared-secret` in Google Secret Manager and install the identical
   strong random value with `npx wrangler secret put GATEWAY_SHARED_SECRET`. Never put
   it in Wrangler vars, source, workflow arguments or chat. Local `.dev.vars` is ignored.
2. Set `ORIGIN_URL` to the Cloud Run HTTPS origin, configure the API custom domain,
   and deploy the gateway. Leave the website's API URL unchanged during preparation.
3. Set backend `GATEWAY_REQUIRED=true`, `GATEWAY_URL`, the shared secret, selected
   primary/fallback credentials, and explicit current model input/output prices. Missing
   prices fail closed before a paid production call. Apply/deploy the backend only after
   the secret has a version. Public API requests without a valid gateway signature get
   403; the platform health URL is also signed. No unsigned production bypass exists.
4. Verify real streaming, rate rejection, accounting, outage/fallback states and owner
   alert delivery, then set the Pages `PUBLIC_API_URL` to the gateway origin.

CI deployment is separately gated by `PUBLISH_API_GATEWAY=true` and the `api-gateway`
environment. It needs `CLOUDFLARE_WORKERS_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`,
`BACKEND_ORIGIN_URL`, and optional `GATEWAY_POLICY_JSON`. Secret installation is an
owner provisioning step, not a workflow echo. The custom domain is owned by this
Worker configuration; don't also create a competing Terraform DNS record.

The gateway is an additional managed state/runtime dependency. Its failure pauses API
admission; the GitHub Pages About/Resume/Writing pages remain independently available.
This authenticates calls at the application boundary; Cloud Run's public network URL
can still receive rejected requests (and incur platform traffic costs). Network-level
protection or private Cloud Run invocation can be added separately if needed.

## Owner recovery

With gateway URL/secret in the ignored backend environment:

```sh
cd backend
uv run python -m app.resilience.admin status
uv run python -m app.resilience.admin reset Spotify
```

Reset a reconnect-required circuit after completing owner reconnection. Billing circuits
probe after their configured cooldown. Ordinary cooldowns admit one real recovery
request; status polling does not call paid models or upstream APIs. Alert emails use the
existing Resend connection and contain service/code/timestamp only. Delivery is best-effort
and incident transitions are deduplicated by the shared coordinator.

Model price settings must cover the configured model's billing, including any enabled
cache/thinking premiums. Conservative input estimates and provider spending controls
are the financial backstops; estimates cannot guarantee an exact invoice cutoff.
