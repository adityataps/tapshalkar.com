# Repository guidance

Personal portfolio: Next.js static export on GitHub Pages; FastAPI and LangGraph on
Cloud Run. Read `README.md` and the agent-centered rework spec for architecture.

- Backend source is `backend/app/`; live integrations are `app/tools/` and agent
  schema, memory operations, model factory, and orchestration are `app/agent/`.
- Python 3.13, uv, pyproject.toml + uv.lock. Models/providers are configuration.
  Never hard-code a model ID or expose credentials in the browser.
- Frontend is static. Fetch runtime data client-side. Read the installed Next.js
  guides named by `frontend/AGENTS.md` before modifying frontend behavior.
- Agent/Tool topology is application-owned; Observation/Context/Entity nodes belong
  to conversations. Only explicit visitor preferences have browser scope.
- Keep Python/TypeScript wire types synchronized. Deletion must remove effective
  model context, not merely hide graph nodes. Preserve tombstones/provenance.
- Graph rendering uses `react-force-graph-2d` behind `dynamic(..., { ssr: false })`.
- SSE framing must preserve partial records and UTF-8 across network chunks.
- Resume education/experience are read dynamically from GitHub; website additions
  live in `backend/content/timeline/`. No cross-repo notification/export dependency.
- No embedding service, vector database, durable trace store, or shared session DB.
- `jobs/graph-gen/`, resume OCR, and old GCP frontend infra are retained migration
  assets, disabled/outside the active runtime. Do not delete live resources casually.
- Terraform owns website DNS in the zone owned by core-infra. Publishing/cutover
  flags default off. Never apply or deploy without the task authorizing it.
- Preserve the dark palette, Georgia headings, and Courier accents. Chat is primary.

Checks: backend `uv run pytest -q`; frontend `npm test`, `npm run lint`, `npm run build`;
infra `terraform fmt -check` and `terraform validate`. Browser tests: README instructions.
