# Agent-centered portfolio implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the weekly knowledge-graph homepage with live agent tools, editable conversation memory, synchronized traces, and a dynamic timeline.

**Architecture:** A request-scoped LangGraph workflow uses normalized model adapters and a tool registry. The browser owns conversation persistence; the server validates graphs and streams ephemeral execution events. Static Pages hosting calls the existing Cloud Run service.

**Tech Stack:** Python 3.13, FastAPI, LangGraph/LangChain provider integrations, httpx, Next.js static export, TypeScript, Terraform.

**Spec:** `docs/superpowers/specs/2026-12-11-agent-website-rework.md`

## Global Constraints

- One agent initially; provider/model configurable; no Voyage or vector database.
- Five node types: Agent, Tool, Observation, Context, Entity.
- Browser-scoped explicit preferences, conversation-scoped graphs, ephemeral traces.
- Preserve secrets and live infrastructure; no deploy, DNS change, or Terraform apply.
- Public provider adapters use bounded reads, TTL caches, timeouts, and source metadata.

## Review Focus

- A forgotten preference must not reappear through old history, summaries, or stored graphs.
- A split SSE record must survive arbitrary network chunk boundaries.
- Tool errors/cancellation/iteration limits must terminate spans and the stream accurately.
- Resume alternate entries and display-only dates must not duplicate or misorder career entries.
- Static export and cross-origin backend calls must work without a Next.js server.

## Task 1: Graph and request contracts

**Files:** `backend/app/agent/schema.py`, `memory.py`, `tests/test_memory.py`.
**Interfaces:** `ChatRequest`, `GraphNode`, `GraphEdge`, `ConversationGraph`; `apply_patch`, `prepare_messages`, `query_graph`.
- [x] Test protected topology, invalid edges, node limits, deletion provenance, and preference scope.
- [x] Run the tests to demonstrate missing behavior, implement the contracts, rerun.

## Task 2: Tools and dynamic content

**Files:** `backend/app/tools/{registry,content,providers,cache,oauth}.py`, `backend/content/`, corresponding tests.
**Interfaces:** `ToolSpec`, `ToolRegistry`, `load_timeline`, provider results with `source`, `observed_at`, bounded `data`.
- [x] Test cached parallel reads, Git commit pinning/profile selection, structured dates and failure fallback.
- [x] Implement narrow Spotify/Trakt/Steam/GitHub/Firecrawl readers and shared Git content loader.
- [x] Test credential failures and refresh-token persistence with mocked HTTP/secrets.

## Task 3: LangGraph execution and API

**Files:** `backend/app/agent/{models,runtime}.py`, `config.py`, `main.py`, routers, backend tests/lockfile.
**Interfaces:** `run_chat_stream(ChatRequest, Settings, ToolRegistry)` emits the spec's SSE event union; GET `/api/topology`, GET `/api/timeline`.
- [x] Test fake-model tools, overlapping spans, graph edits, malformed inputs and bounded termination.
- [x] Implement configurable model factory and request-scoped graph; preserve shielding/rate limiting.
- [x] Remove startup GCS snapshots/Voyage and replace obsolete endpoint tests with new behavior.

## Task 4: Chat, topology, waterfall, browser memory, timeline

**Files:** `frontend/lib/{agent,storage,sse}.ts`, `frontend/components/workspace/`, homepage, `/timeline`, nav/CSS.
**Interfaces:** TypeScript mirrors server schema; span hover selects topology edges and graph node provenance.
- [x] Test stream framing, browser history/preferences/deletion and stale-snapshot protection.
- [x] Build chat-centered responsive workspace, stable topology and context inspector, per-response waterfall.
- [x] Build dynamic timeline and add navigation; verify lint, TypeScript and static export.

## Task 5: Deployment configuration, docs, final review

**Files:** Pages workflow, backend workflow, Terraform variables/DNS/secrets/runtime settings, README and example env.
- [x] Prepare gated Pages publishing and staged Cloudflare cutover; pause legacy graph scheduler/deployment.
- [x] Add backend credentials and configurable LLM settings without deleting historical secret values.
- [x] Document local setup, live-content behavior, deletion semantics and deployment/cutover sequence.
- [x] Run complete suites and static build, Terraform checks, then fresh whole-branch review and fixes.

## Execution ledger

- Ruling: The user's explicit “let's implement” authorizes continuous native execution; no additional plan-approval round.
- Baseline: Python auto-selection chose 3.15, incompatible with the locked watchfiles build. Pin project Python to 3.13 as specified by the repository architecture.
- Pre-flight: Tasks 1–4 share graph and event contracts; Python uses snake_case on the wire, mirrored directly by TypeScript.
- Verification: 41 backend tests and 10 frontend tests pass; ESLint, Python correctness checks, TypeScript/static export, Terraform validation/format, and the dependency audit pass. Both browser tests pass, using real public timeline reads and mocked paid-model responses; desktop/mobile screenshots inspected.
- Provider compatibility: instantiated and bound tools with Anthropic, OpenAI, and Google adapters using dummy credentials without making provider requests. Real model and private integration calls remain deployment checks once credentials/model are configured.
- Migration: publish flags default off. Legacy infrastructure is retained, scheduler pause is staged, and no Terraform apply, deployment, or DNS mutation has run.
- Final review: completed one fresh read-only whole-branch review of tracked changes and new files. No critical findings; all three important findings fixed with regressions: bounded graph/preference reconciliation without empty-memory replacement, cumulative provenance on node upserts, and monotonic cross-tab tombstones with an explicit clear generation. Browser tests also force stale writes between two real tabs before reload.
- Additional correction: the model's graph index now includes complete JSON entries within its budget and prioritizes saved preferences; no mid-entry string truncation.
- Review scope rulings: deferred integrations/embeddings remain excluded; paid/live provider calls and deployment/DNS/TLS checks belong to the staged deployment; legacy graph API compatibility after cutover is intentionally outside this replacement architecture.
- Live setup follow-up: authenticated to the website's actual project, `tapshalkar-com-web`; reused existing credentials in an ignored mode-0600 local environment. Kept the old backend's Anthropic model in local configuration. Verified real model/tool/SSE execution, graph edits and saved preferences; GitHub, Steam, dynamic timeline, Firecrawl search and page reads pass live checks. No deployment or DNS changes.
- Media follow-up: Spotify reports a revoked refresh token; Trakt's legacy token reports `session not found`. Updated Trakt OAuth to the current `auth.trakt.tv` origin and added an owner-only local reconnect CLI using Spotify PKCE/loopback callbacks and Trakt device approval, with direct Secret Manager/local token persistence. Backend suite now has 45 passing tests. Account approval remains a manual owner action.
- UI iteration: restored the original small-dot force canvas with hover-only labels and free node dragging. Retained trace correlation and domain colors. Visual browser check confirmed hover tooltips, a 70-pixel node drag, and a stable roughly 10-pixel dot diameter after auto-fit; lint, static build, and both browser tests pass.
- Firecrawl production storage: the key is verified locally. Terraform already declares `firecrawl-api-key` and runtime injection; its production secret version is still part of the staged deployment.
- Reconnect debugging: the local environment contained Firecrawl but had lost the other runtime settings. Restored missing fields from Secret Manager without replacing nonempty values; preserved Firecrawl and mode 0600. A dedicated safe configuration error now names missing client variables and the actual `.env` path. Both provider CLI paths pass preflight; subprocess regressions cover missing settings without credential disclosure. Backend suite: 47 passing tests. Owner authorization remains required.
- Spotify owner reauthorization completed; a live recent-listening read returns 10 records. Trakt device-code initialization returns HTTP 401 `invalid_client` / `client not found` for the configured client ID, including with standard API headers; owner has been asked to verify the current app and credential pair. CLI now provides safe, explicit guidance for this response. Backend suite: 48 passing tests. No credential values are logged by these checks.
- Trakt migration: owner supplied a new public client ID without a client secret and confirmed the registered URI `http://127.0.0.1:8765/callback`. Replaced device approval with Authorization Code + S256 PKCE; the same verifier/redirect are bound to the token exchange. New authorization request reaches Trakt sign-in without an immediate redirect error. HTTPS callback URLs are also supported through a hidden terminal prompt with origin/path/state validation. Secret-free refresh, tool availability, backend Secret Manager injection, and setup docs now match public-client PKCE. Legacy client-secret resources remain retained, outside the active backend.
- Trakt credential persistence: successful owner approval stores the refresh token and current public client ID together in Secret Manager, plus the local refresh token. Spotify's existing Basic-auth/PKCE exchange is preserved and tested. Backend suite now has 54 passing tests, including actual loopback HTTP callbacks for valid/wrong state and denied approval; Terraform validation/format and Python checks pass. Final Trakt account approval/live watching fetch remains pending owner action.
- Trakt account limit: owner reached the connection-limit screen with Sonarr/Radarr already connected. No existing app was disconnected. Confirmed the new client ID can read the public API; added optional username-based reads of public history/watchlist/watching without OAuth. The adapter first requires an explicitly public profile, and public-mode Terraform omits Trakt refresh-token injection/write permissions. Owner's profile username/public status is pending before a live owner-data check; OAuth remains available for private profiles.
- Trakt public setup completed: owner supplied `adits`; its profile explicitly reports public. Live history returns 10 records; current-watching and watchlist reads both succeed with empty results. Configured local `TRAKT_USERNAME=adits` and the website Terraform default/example; synchronized the verified public client ID to the existing Secret Manager secret (version 2). No OAuth token or account connection is needed. A real streamed chat used Watching, created a sourced Observation, and completed successfully with correlated spans. All 58 backend tests, Python checks, Terraform validation/format, and diff checks pass. No deployment or DNS change.
- Canvas physics follow-up: reproduced the 120-frame cutoff (about 2 seconds in 60 Hz headless Chromium) and camera fit tied to that cutoff. Removed the hard limit, let alpha cool naturally, and moved animated auto-fit to node-set/viewport changes. A subsequent drag-after-cooling check exposed the library resetting only its frame counter while alpha remained below our stop threshold; nodes could be dragged but stayed fixed on release. Explicitly reheat on drag and drag end. Real browser checks now show a 60-pixel drag and spring movement after release, repeated successfully after a second full cooldown (about 80 and 60 pixels of release movement). Small dots, hover-only labels, trace highlighting, and reduced-motion behavior remain. ESLint, static build, and both existing browser tests pass. Idle continuous-motion preference has been asked separately; current behavior settles while idle and reheats for gestures.
- Streaming and inspection iteration: assistant words fade as they arrive without remounting earlier text at completion. Graph and Trace share accessible keyboard-operable tabs, per-response trace selection, and cross-linked step inspection; graph positions/zoom survive switching and hidden rendering pauses. Node arrivals, trace focus, and live waterfall bars transition smoothly; cancellation closes running spans. Timed SSE browser checks confirm stable word elements, live trace timing, graph preservation, and reduced-motion behavior.
- Viewport and navigation iteration: constrain the workspace to the viewport (100vh cap with dynamic viewport sizing), with internal chat/trace scrolling; both panels remain usable on desktop and stacked mobile layouts. Remove duplicate intro links; main navigation is About, Timeline, Resume, Writing. Hover tooltips include a domain-colored node type, label, and description. Timeline filters animate row collapse/expansion while retaining details state and making filtered entries inert.
- Producer edges: graph updates now derive stable tool-to-record edges from lookup span provenance, following source nodes to connect observations, entities, and context. Direct context falls back to the agent. Persisted producer edges carry origins into later invocations without durable traces; existing connections are reused and graph limits/atomic updates still apply. Regression coverage verifies two independent tools, derived records, later-turn ancestry, and direct preferences. All 59 backend tests, 10 frontend tests, Python correctness checks, ESLint, static export, and both browser tests pass. Additional browser checks confirm colored tooltip contents, intermediate filter animation geometry, and no workspace page overflow at 1440×768, 1280×720, 390×844, and 320×568. No deployment or DNS changes.
