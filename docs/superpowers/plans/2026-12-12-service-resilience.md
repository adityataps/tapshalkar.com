# Service resilience implementation

Approved scope: all three additions from the architecture discussion. Keep limits,
budgets, model/provider fallbacks configurable; push the branch, never deploy implicitly.
Base checkpoint: 38b09c3 (pushed). Existing architecture/spec remains authoritative.

## Tasks
1. Shared operational contract, authenticated gateway, durable counters/budget leases.
   Add local Python coordinator for dev and a Cloudflare Worker/Durable Object for
   production. Test admission, expiry, accounting, signatures, bypass prevention.
2. Structured provider failures, bounded retries/circuit breakers, model failover,
   per-run limits/deadline, dated stale cache, owner incident/recovery notifications.
   Test deterministic failures with fake providers; never spend credits in tests.
3. Graph/trace/composer service status, deployment configuration, docs and review.
   Preserve static export and current canvas. Verify frontend/backend/gateway suites,
   lint/build, browser behavior, Terraform, final review, then push verified commits.

## Global contracts
Operational RPC: admit, claim, release, reserve, settle, check, report, status.
Only counters, expiring leases/reservations and sanitized service health are durable.
SSE adds service_status and service_event; spans carry safe structured failures.
Gateway signs method/path/body and admission identity; backend rejects unsigned
production API requests. Internal coordinator RPC requires the same secret.
All deadlines, retries, cache freshness, budgets and primary/fallback models are settings.

## Ledger
- Ruling: explicit implementation/push authorization covers branch commits and pushes;
  deployments/DNS remain staged. Costs if wrong: no production behavior changes yet.
- Pre-flight: gateway/Python must share RPC field names and unit conventions (USD
  microdollars, UTC window timestamps, millisecond leases); frontend consumes safe
  service status, not provider exception text. Test parity across implementations.
- Task 1 complete: authenticated Worker/Durable Object RPC, configurable shared admission,
  expiring single-claim leases and conservative USD reservations. Real workerd integration
  verifies signed origin calls, blocked private RPC, streaming and shared rejection.
- Task 2 complete: safe failure categories, retries, shared circuit cooldown/probe,
  model/provider failover before visible output, overall deadline, cumulative output
  budget, input bound, freshness-specific caches, owner incident/recovery notification
  and owner circuit reset command. No paid calls used in verification.
- Task 3 complete: graph health/tooltips, trace activity with correlated server times,
  fallback/outage composer notices, configurable Terraform runtime map and separately
  gated gateway workflow. Pages remains static; no deployment/DNS mutation.
- Separate-worktree QA: cherry-picked b59d19c (original9b2c21c) to reuse existing empty
  conversations under repeated/stale clicks without evicting history. Full evidence in
  docs/qa/2026-12-12-workspace.md. Checkpoint pushed before remaining implementation.
- UI follow-ups: self-hosted IBM Plex Mono; longer9px/5px dashed provenance paths flow
  from records toward their producer at the user-tuned6px/s. Motion changes affect only
  dash offset and respect reduced motion. Native browser measurements verified speed,
  font load, streaming DOM stability, cancellation, tooltips and viewport bounds.
- Final review: one fresh read-only whole-branch review, no Critical findings. Fixed all
  four Important findings: gateway policy JSON default expansion, cache hits falsely
  reporting recovery, authored wrappers discarding cache provenance, wrapped Gemini
  exceptions losing401/429 categories. Cache recovery, authored fallback and wrapped
  errors have observed RED→GREEN regressions; actual Gemini adapter cases also pass.
- Final Ruling: regraded perpetual admission polling and zero-time retry events as
  Important: they impair scale-to-zero costs and the promised trace accuracy. Fixed
  polling with a RED→GREEN browser clock test; all runtime service events now correlate
  to their node/edge and server-relative time. Cost if wrong: minor metadata/timer changes.
- Latest scope addition: agent retention prefers individual entities grouped by dated
  observations; stable provider IDs allow membership in multiple groups. Observation
  inspector can request agent-driven expansion. Refining an existing observation retains
  old evidence rather than requiring a fresh lookup; exact-ID graph reads now work.
  Both historical-provenance refinement and exact-ID lookup observed RED→GREEN.
- Deployment setup remains explicit: matching gateway secret, real Cloud Run origin,
  current primary/fallback model prices/credentials, API hostname and publish flags.
  Production fails closed on absent model prices. Local development defaults to
  in-memory operational state and disabled USD budgets; token/time limits still apply.
- Deferred minors: none; reviewer findings addressed. Actual iPhone/Safari touch and
  on-screen-keyboard behavior remains outside the Chromium emulation QA performed here.
- Final verification:77 backend tests,12 frontend unit tests,5 integrated browser tests,
  and5 gateway tests pass. Python correctness checks, frontend ESLint/static export,
  gateway TypeScript/dry-run, Terraform format/validation and diff checks pass. Native
  font/dash/stream/timeline/viewport checks pass; a cramped320px nav gap was corrected
  after screenshot review. No sensitive environment files are staged; credential-pattern
  scan of the staged implementation found no matches.
- PR readiness: merged current main bc27c87, retaining dependency/security updates,
  CI and removal of the old resume-parser pipeline. Updated resume links to the stable
  resume.pdf alias; PUBLIC_API_URL now selects the gateway when gateway auth is required.
  Backend77, legacy job21 and frontend12 tests/lint/build pass after synchronization;
  legacy job explicitly pins Python3.13 to avoid selecting unsupported3.15 wheels.
- Ruling: keep Cloudflare~>4.52 rather than main's un-migrated v5 constraint. Fresh
  isolated init with Cloudflare5.30/Google8.12 proves existing zone/record/rules schema
  invalid; Cloudflare4.52.11/Google8.12 validates successfully. A state-aware v5 upgrade
  is separate work; cost if deferred: remain on the compatible v4 provider meanwhile.

- User steering supersedes the temporary Cloudflarev4 ruling: implement v5 now.
  DNS uses v5 filter/FQDN/record/object-rule schema with explicit moved blocks for
  apex,www,subdomain; require Terraform>=1.8 and Cloudflare>=5.29. Configuration is
  validated with fresh providers; no remote state, live DNS plan or apply is authorized
  by this change. Deployment must verify the documented v4 stepping stone and backup.

- v5 verification: fresh init selects Cloudflare5.30.0/Google8.12.0. Two isolated
  mock-provider plan tests cover legacy and Pages DNS/redirect/API URL behavior and
  pass without credentials or remote state. Add these checks to CI with Terraform1.17.3
  and commit provider lock checksums for darwin_arm64/linux_amd64. This supersedes the
  temporary v4 compatibility decision; first live migration still requires reviewed state.

- Tool-limit follow-up: execute calls from the last allowed round, close skipped calls
  with ToolMessages, and generate a final answer with further tools disabled. Successful
  replies remain saved normal conversation context; Trace records the limit transition.
  Raise configurable defaults/local settings to24 calls/8 rounds. Reserve1000 tokens
  within the existing4000-token total for the answer; input/USD/time caps still apply.
  Real adapter binding checks cover Anthropic's structured no-tools option plus OpenAI
  and Gemini. Regression tests use scripted models and mocked streaming, no paid calls.
  Verification:83 backend,12 frontend unit and6 integrated browser tests pass. Frontend
  lint/static export, Python correctness/format checks and Terraform validation pass.
- Local Claude5.5 follow-up: finalization must preserve the original request prefix
  when signed thinking is returned. Append the final-answer instruction after tool
  results instead of rewriting the system prompt. A RED→GREEN regression checks the
  actual Anthropic request serialization, including empty signed thinking blocks and
  the appended instruction.84 backend tests pass; no paid verification calls were used.
  Local backend reload clears the circuit opened by the rejected request.
- Entity retention follow-up: user trace showed successful empty updated-ID lists.
  Reject no-op graph patches; return bounded schema/provenance issues for repair
  without raw validation inputs. Explicitly retain named tracks/artists as Entities,
  dated listening snapshots as Observations, and compact related updates before prose.
  RED→GREEN regressions cover empty rejection and agent repair with the original source,
  producer edges and track/artist relationships. Check the real adapters retain the
  graph tool: Anthropic drops top-level union constraints, so enforce nonempty changes
  server-side and describe the requirement in the compatible object schema.
  Verification:89 backend tests pass with warnings treated as errors; no paid calls.
- Graph palette follow-up: color by node type using a shared typed palette for the
  canvas, tooltip, inspector, legend and keyboard node browser. Agent red, Tool blue,
  Observation amber, Context purple, Entity green. Fresh browser fixture with all five
  types verifies colors;12 unit/6 browser tests, frontend lint and static export pass.
