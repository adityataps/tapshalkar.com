# GitHub Actions — Required Repository Variables & Secrets

The agent-centered rework replaces frontend GCS deployment with GitHub Pages.
See the root README's deployment/cutover section for current instructions.
Frontend and backend checks run on PRs; publishing is gated by
`PUBLISH_WEBSITE_PAGES`, `PUBLISH_AGENT_BACKEND`, and `PUBLISH_API_GATEWAY`.
`PUBLIC_API_URL` is baked into the static frontend and points to the gateway when
production gateway authentication is enabled. Graph synthesis is manual-only and
requires its legacy enablement variable. The resume OCR pipeline has been removed. The setup notes
below describe the previous GCS/CDN deployment.

Configure these in **GitHub → Settings → Secrets and variables → Actions**.

## Repository Variables

| Variable | Value |
|---|---|
| `GCP_PROJECT_ID` | GCP project ID |
| `GCP_REGION` | `us-central1` |
| `GCS_BUCKET` | value from `terraform output -raw bucket_name` |
| `WIF_PROVIDER` | value from `terraform output -raw wif_provider` |
| `WIF_SERVICE_ACCOUNT` | value from `terraform output -raw github_actions_sa_email` |
| `BACKEND_IMAGE` | `us-central1-docker.pkg.dev/YOUR_PROJECT/tapshalkar/backend` |
| `JOB_IMAGE` | `us-central1-docker.pkg.dev/YOUR_PROJECT/tapshalkar/graph-gen` |
| `CDN_URL_MAP` | `tapshalkar-url-map` |

## Repository Secrets

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Anthropic API key |
| `GITHUB_TOKEN` | Personal Access Token (PAT) with `public_repo` scope — needed by the graph-gen job to read repository data. NOT the auto-provided `GITHUB_TOKEN` from Actions. |
| `SPOTIFY_CLIENT_ID` | Spotify app client ID |
| `SPOTIFY_CLIENT_SECRET` | Spotify app client secret |
| `SPOTIFY_REFRESH_TOKEN` | Spotify refresh token |
| `STEAM_API_KEY` | Steam web API key |
| `STEAM_USER_ID` | Steam user ID |
| `RESEND_API_KEY` | Resend API key |
