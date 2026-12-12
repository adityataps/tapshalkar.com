locals {
  secret_ids = [
    "gateway-shared-secret",
    "anthropic-api-key",
    "openai-api-key",
    "google-api-key",
    "firecrawl-api-key",
    "voyage-api-key",
    "spotify-client-id",
    "spotify-client-secret",
    "spotify-refresh-token",
    "steam-api-key",
    "github-token",
    "resend-api-key",
    "trakt-client-id",
    "trakt-client-secret",
    "trakt-refresh-token",
  ]

  # Keep legacy secret resources until the cutover is verified, but give the new
  # runtime only the selected provider and connected integrations.
  backend_secret_env = merge(
    { "RESEND_API_KEY" = "resend-api-key" },
    var.gateway_required ? { "GATEWAY_SHARED_SECRET" = "gateway-shared-secret" } : {},
    contains([var.llm_provider, var.fallback_provider], "anthropic") ? { "ANTHROPIC_API_KEY" = "anthropic-api-key" } : {},
    contains([var.llm_provider, var.fallback_provider], "openai") ? { "OPENAI_API_KEY" = "openai-api-key" } : {},
    contains([var.llm_provider, var.fallback_provider], "google_genai") ? { "GOOGLE_API_KEY" = "google-api-key" } : {},
    contains(var.enabled_integrations, "github") ? { "GITHUB_TOKEN" = "github-token" } : {},
    contains(var.enabled_integrations, "firecrawl") ? { "FIRECRAWL_API_KEY" = "firecrawl-api-key" } : {},
    contains(var.enabled_integrations, "steam") ? { "STEAM_API_KEY" = "steam-api-key" } : {},
    contains(var.enabled_integrations, "spotify") ? {
      "SPOTIFY_CLIENT_ID"     = "spotify-client-id"
      "SPOTIFY_CLIENT_SECRET" = "spotify-client-secret"
      "SPOTIFY_REFRESH_TOKEN" = "spotify-refresh-token"
    } : {},
    contains(var.enabled_integrations, "trakt") ? {
      "TRAKT_CLIENT_ID" = "trakt-client-id"
    } : {},
    contains(var.enabled_integrations, "trakt") && trimspace(var.trakt_username) == "" ? {
      "TRAKT_REFRESH_TOKEN" = "trakt-refresh-token"
    } : {},
  )
}

resource "google_secret_manager_secret" "secrets" {
  for_each  = toset(local.secret_ids)
  secret_id = each.key

  replication {
    auto {}
  }
}

# Allow backend SA to access its secrets
resource "google_secret_manager_secret_iam_member" "backend_secrets" {
  for_each  = toset(values(local.backend_secret_env))
  secret_id = google_secret_manager_secret.secrets[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.backend.email}"
}

resource "google_secret_manager_secret_iam_member" "refresh_token_writer" {
  for_each  = toset([for provider in ["spotify", "trakt"] : "${provider}-refresh-token" if contains(var.enabled_integrations, provider) && (provider != "trakt" || trimspace(var.trakt_username) == "")])
  secret_id = google_secret_manager_secret.secrets[each.key].secret_id
  role      = "roles/secretmanager.secretVersionAdder"
  member    = "serviceAccount:${google_service_account.backend.email}"
}

# Allow graph-gen SA to access its secrets
resource "google_secret_manager_secret_iam_member" "graph_gen_secrets" {
  for_each = toset([
    "anthropic-api-key",
    "voyage-api-key",
    "spotify-client-id",
    "spotify-client-secret",
    "spotify-refresh-token",
    "steam-api-key",
    "github-token",
    "trakt-client-id",
    "trakt-client-secret",
    "trakt-refresh-token",
  ])
  secret_id = google_secret_manager_secret.secrets[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.graph_gen.email}"
}
