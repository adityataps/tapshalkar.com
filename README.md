# tapshalkar.com

A conversational portfolio: ask about Aditya's work and interests, inspect the tools
used to answer, and explore the conversation's evolving graph.

## Architecture

- **Frontend:** Next.js static export on GitHub Pages, with Cloudflare DNS/redirects.
- **Backend:** FastAPI on Cloud Run. A request-scoped LangGraph workflow calls tools
  concurrently and streams text, trace spans, and validated graph edits over SSE.
- **Models:** configurable Anthropic, OpenAI/OpenAI-compatible, or Google GenAI
  adapters. Both `LLM_PROVIDER` and `LLM_MODEL` are required; model IDs are not in code.
- **Tools:** Spotify listening, Trakt watching, Steam games, public GitHub projects,
  career/timeline, authored bio/writing, Firecrawl public search and page retrieval.
- **Content:** education/experience come directly from the resume repository at a
  pinned commit per refresh. Website timeline additions live in `backend/content/timeline/`.
  The timeline endpoint and career tool share a cached loader. No export/notify pipeline.
- **Memory:** browser-local conversations and graphs, shared explicit visitor
  preferences, and transient per-response traces. No session database or checkpointer.
- **Graph:** Agent/Tool topology is generated from registered capabilities. The agent
  creates Observation, Context, and Entity nodes through `update_graph`; `query_graph`
  uses bounded text matching and relationship traversal. No embeddings/Voyage service.

Apple Books, Health, BookOrbit, and homelab integrations are deferred. `jobs/graph-gen/`
is a legacy migration asset, outside the new runtime. The old resume OCR pipeline
has already been removed on main.

## Local development

Use Python 3.13 and Node.js 22+.

```sh
cd backend
cp .env.example .env
# Set LLM_PROVIDER, LLM_MODEL and its API key. Add source credentials as desired.
uv sync --locked
uv run uvicorn app.main:app --reload
```

In another terminal:

```sh
cd frontend
cp .env.example .env.local
npm ci
npm run dev
```

The frontend calls `NEXT_PUBLIC_API_URL` (default development example: localhost:8000).
Unconfigured integrations remain visible but unavailable in the topology and are
excluded from the model's tool list. The public timeline works without an LLM key.
GitHub tokens are optional for public reads but help with rate limits.

Credentials belong in ignored `.env` files locally and Secret Manager in production.
`GCP_PROJECT_ID` enables durable Spotify/Trakt refresh-token rotation: the backend
reads the latest token and writes replacement secret versions. Without it, replacement
tokens survive only in the local process; use cloud credentials for durable local testing.
Never put provider credentials in frontend variables or browser storage.

If a media refresh token has been revoked or expired, reconnect locally:

```sh
cd backend
uv run python -m app.tools.connect spotify
uv run python -m app.tools.connect trakt
```

The website uses the public Trakt profile `adits`. Set `TRAKT_USERNAME` for this mode:
the watching tool uses named public-profile endpoints with the app client ID and no access token. This
does not add an account connection. The adapter requires the profile to explicitly
report `private: false` before fetching activity. Set Terraform's `trakt_username`
to the same username for deployment; the backend then needs no Trakt refresh-token
secret access. Leave the username empty to use account OAuth for a private profile.

For Spotify, register `http://127.0.0.1:8765/callback` in the existing app's Redirect
URIs, then approve access in the browser opened by the command. The local callback
uses PKCE and state validation and listens only on loopback.

Trakt uses Authorization Code with PKCE and a public `TRAKT_CLIENT_ID`; no client
secret is required for sign-in or refresh. Set `TRAKT_REDIRECT_URI` to the exact URI
registered in the updated app, or pass `--redirect-uri`. Trakt recommends HTTPS for
production. For a registered local loopback URI, the command receives the callback
automatically. For HTTPS, approve access, then paste the full redirected browser URL
into the terminal's hidden prompt; origin, path, and state are validated before exchange.

Commands save replacement refresh tokens directly to Secret Manager when
`GCP_PROJECT_ID` is set, and update the ignored local `.env` with mode 0600. A successful
Trakt reconnect also updates its cloud client ID, keeping it paired with the new token.
Tokens are never printed. Restart the local backend after reconnecting.

## Content

The resume loader selects education, professional experience, and research entries
from `profiles/default.yaml`, avoiding alternate/expanded duplicates. It supports the
current combined education entry and display dates as well as optional ISO start/end
fields. Missing dates stay unknown. Source URLs and revision IDs travel with entries.

Website entries are Markdown with YAML front matter:

```yaml
---
id: example-project
category: project
title: A project title
organization: An organization or personal project
start: "2026-12"
end: null
tags: [Python]
url: https://github.com/adityataps/example
---
```

The Markdown body supplies the longer description. Biography is in
`backend/content/bio.md`; writing remains in `frontend/content/blog/`. These are read
from GitHub at runtime. Bundled bio/timeline entries support the initial migration
before those new paths reach the default branch.

Content caches refresh after five minutes and may serve a labeled last-good result
for up to an hour during an upstream outage. Timeline partial-source failures are
visible. Live media tools use shorter per-source caches and retain observation times.

## Memory and traces

The browser saves up to 12 recent conversations, 60 messages per conversation, and
20 shared preferences under `aditya-conversations-v1`. Requests send at most 40
eligible messages; the backend additionally caps history characters and graph size.
The graph holds at most 120 nodes and 240 edges. Reconciliation reserves space for
application topology and shared preferences, then keeps recent conversation nodes.
Browser storage can be cleared from the chat footer. Cross-device synchronization is
outside scope. Traces and tool-result previews are never written to browser storage.

Selecting a dynamic graph node offers deletion. Saved preferences are removed across
conversations; other nodes are conversation-scoped. Deletion cascades through recorded
provenance, marks source/affected transcript messages as excluded, and records IDs so
old graph snapshots cannot restore them. An active response is stopped before editing
memory. Deleted content is excluded from subsequent model input; historical transcript
wording can remain visible. Data already sent to a provider cannot be retracted.
Tabs merge deletion records rather than replacing them with older snapshots. Clearing
all browser memory advances a reset generation, preventing stale tab writes from
restoring the previous conversations or preferences.
New source lookups can independently retrieve facts again; deletion is not a global
ban on discovering an entity. Application Agent/Tool nodes are protected.

Graph and Trace share a tabbed panel. Each reply links to its own waterfall, with a
response selector for earlier traces. Selecting a step opens input/result summaries;
**View in graph** highlights its topology edge and linked observations. Selecting a
recorded graph connection opens its latest call in Trace. Tabs preserve graph positions
and zoom, pausing canvas rendering while hidden. Streamed text fades in word by word;
reduced-motion preferences disable fades and animated graph effects.
The chat workspace fits within the viewport, with long conversations and trace details
scrolling inside their panels. Node tooltips show the colored type, name, and description.
The main navigation is About, Timeline, Resume, Writing; timeline filtering animates
entries in place while preserving expanded details and excluding hidden entries from focus.

Retained observations, entities, and context automatically receive producer edges from
their source tools, following recorded provenance through derived nodes. Direct context
without a tool source connects to the agent. These links persist with the conversation
graph independently of the temporary trace, including across later turns.

Waterfalls use server-relative timing, with a live clock while a response is running.
Model traces expose context IDs/counts and usage when available, not hidden reasoning
or system prompts.

## Verification

```sh
cd backend && uv run pytest -q
cd frontend && npm test && npm run lint && npm run build
cd infra && terraform init -backend=false && terraform validate && terraform fmt -check
```

Browser tests use the local backend on port 8010 and frontend on 3010:

```sh
# backend terminal
uv run uvicorn app.main:app --port 8010
# frontend terminal
NEXT_PUBLIC_API_URL=http://localhost:8010 npm run dev -- --port 3010
# test terminal, in frontend/
npx playwright install chromium
npm run test:e2e
```

The browser suite uses real public timeline reads and mocked paid-model responses.
Screenshots are written to `frontend/test-results/`. Backend tests mock external services.

## Deployment and staged cutover

Checks run on PRs. Publishing is gated during migration:

1. Set `llm_provider`, `llm_model`, and `enabled_integrations` in Terraform. Provision
   Secret Manager versions for the selected model and enabled sources, including
   Firecrawl. Terraform grants source access and refresh-token version-write rights.
2. Coordinate the runtime configuration apply with a backend deployment. Set
   `publish_agent_backend=true` / Actions variable `PUBLISH_AGENT_BACKEND=true`, then
   run the backend workflow from main. Verify health, CORS, tools, and streaming.
3. Configure repository **Settings → Pages → GitHub Actions** and custom domain
   `aditya.tapshalkar.com`. Verify domain ownership. Terraform supplies `PUBLIC_API_URL`
   from Cloud Run. Set `publish_website_pages=true` to enable Pages deployment.
4. Build/deploy Pages, then review a Terraform plan with `use_github_pages=true`.
   This changes `aditya` to a DNS-only GitHub Pages CNAME and moves apex/www redirects
   to Cloudflare, preserving paths and queries. Verify TLS and direct route refreshes.
   If this zone already has a dynamic-redirect ruleset, merge/import it before applying;
   a zone has one ruleset per phase.
5. The legacy graph scheduler is paused on apply; legacy job/OCR workflows are manual
   and disabled unless explicitly re-enabled. After cutover verification, retire the
   old load balancer/CDN/bucket, job, OCR, unused IAM, and historical Voyage secrets in
   a separate reviewed Terraform change. Existing data/resources are retained here.

This project owns its website DNS records; `core-infra` owns the shared Cloudflare zone.
The new API uses the Cloudflare gateway in front of Cloud Run, preserving scale-to-zero
hosting. Gateway limits and budgets coordinate across backend instances; the existing
load-balancer policy continues protecting the old route until retirement. Cloudflare
custom-domain ownership for the API is documented in gateway/README.md.

## Service resilience

The Cloudflare API gateway and shared operational store live in [`gateway/`](gateway/README.md).
It authenticates backend calls, limits IP/browser request rates, coordinates site-wide
active chats, and reserves/reconciles configurable daily/monthly model spending. Local
backend development uses an in-memory coordinator; set `GATEWAY_REQUIRED=true` for
production. The Terraform default requires the gateway and provisions its secret reference.

The backend owns configurable overall deadlines, cumulative output tokens, context-size
bounds, tool budgets/concurrency, retry counts, stale-data windows, and an optional
`FALLBACK_PROVIDER`/`FALLBACK_MODEL`. Failover occurs before visible output; partial
replies remain interrupted. SDK retries are disabled so application retries share the
same budget. Each attempt reserves estimated cost; missing usage is not refunded.
Explicit model price settings are required before paid production calls.

Tool exploration defaults to `MAX_TOOL_CALLS=24` across `MAX_TOOL_ROUNDS=8` model
rounds. When either limit is reached, completed tool results feed a final model call
with further tools disabled. `FINAL_RESPONSE_TOKENS=1000` reserves answer space within
the existing `RUN_OUTPUT_TOKENS=4000` total; it does not increase the total token or
spending budget. The final answer remains subject to input, spending and time limits.
Trace records this transition without marking a successful answer as interrupted.

The agent retains named source items as Entities (for example tracks and artists),
with dated Observations grouping activity. Graph updates reject empty changes and
return bounded validation feedback so the agent can repair its patch using the same
evidence. Saved nodes retain their source-tool connections; graph creation remains
agent-driven and subject to the configured run budgets.

Structured service failures drive shared cooldowns, one-request recovery probes,
reconnection states, and optional incident/recovery emails (`OWNER_ALERT_EMAIL`).
Graph tooltips/inspectors show observed service health. Trace activity records retries,
cache fallbacks and model switching; the composer explains model outages with links to
static pages. No service probes spend model credits. Current playback never falls back
to expired data; recent activity and authored content have independently configurable
stale windows. Last-good source caches remain per-instance and can be empty after a
cold start. Model Armor retains its existing optional input screening/fail-open behavior.

The workspace uses locally bundled IBM Plex Mono. Dashed provenance paths slowly flow
from retained records toward their source while respecting reduced-motion preferences.

Observation inspectors offer **Expand into connected nodes**. This asks the agent to
refine an aggregate using its retained evidence: separate entities, dated observation
groups, and source-tool connections. Stable service IDs share the same entity between
groups (for example Skyrim in both recent and most-played Steam lists). Graph queries
accept exact record IDs; refining an old snapshot preserves its original provenance.

Cloudflare uses provider v5 with explicit DNS resource moves and Terraform >=1.8.
Before applying the first live v5 plan, follow the [state migration notes](docs/deployment/cloudflare-v5.md).
The provider/state migration and GitHub Pages DNS cutover are separate deployment steps.
