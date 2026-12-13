# GitHub Actions

`ci.yml` runs on every pull request and main push:

- Python 3.13 lockfile checks and tests for the backend and retained legacy graph job.
- Frontend unit tests, TypeScript checks, lint, and static build.
- Gateway TypeScript checks, policy and Durable Object tests, and deployment dry run.
- Terraform formatting, validation, and mock-provider rollout tests without cloud access.

The deployment workflows also check their components before publishing. PR checks
need no production credentials and make no paid model calls. Browser regression
tests are run separately with `npm run test:e2e`; see the root README for local setup.

## Production publishing

Publishing requires main plus the corresponding repository variable:

| Workflow | Enablement variable | Destination |
|---|---|---|
| `deploy-frontend.yml` | `PUBLISH_WEBSITE_PAGES=true` | GitHub Pages, `github-pages` environment |
| `deploy-backend.yml` | `PUBLISH_AGENT_BACKEND=true` | Cloud Run |
| `deploy-gateway.yml` | `PUBLISH_API_GATEWAY=true` | Cloudflare Worker, `api-gateway` environment |

Terraform manages `PUBLIC_API_URL` (compiled into the frontend), the frontend and
backend publishing variables, and the backend's GCP/WIF/image variables:
`GCP_PROJECT_ID`, `GCP_REGION`, `WIF_PROVIDER`, `WIF_SERVICE_ACCOUNT`, and `BACKEND_IMAGE`.

The `api-gateway` environment needs:

| Setting | Kind |
|---|---|
| `CLOUDFLARE_WORKERS_API_TOKEN` | Secret with Workers deployment permissions |
| `CLOUDFLARE_ACCOUNT_ID` | Variable |
| `BACKEND_ORIGIN_URL` | Variable containing the Cloud Run HTTPS origin |
| `GATEWAY_POLICY_JSON` | Optional variable overriding shared limits and budgets |

Model and integration credentials live in Google Secret Manager and are injected
into Cloud Run. The identical gateway shared secret must be provisioned in Secret
Manager and as the Worker's `GATEWAY_SHARED_SECRET`; CI does not print or install it.
See the root README and `gateway/README.md` for provisioning and cutover order.

## Legacy graph job

`deploy-job.yml` is manual-only and requires `ENABLE_LEGACY_GRAPH_JOB=true`.
Its `JOB_IMAGE` variable and retained GCP resources support rollback. The scheduler
is paused after the agent rollout. Legacy GCS/CDN variables are not needed for Pages.

## Dependency updates

Dependabot covers frontend and gateway npm packages, both uv projects, Terraform,
and Actions. Unsupported major ESLint/TypeScript frontend upgrades are deferred
until the installed Next.js lint configuration supports them. Keep `npm ci` peer
dependency checks enabled so incompatible proposals fail before deployment.
