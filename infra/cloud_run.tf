resource "google_cloud_run_v2_service" "backend" {
  name     = "backend"
  location = var.region

  template {
    service_account                  = google_service_account.backend.email
    max_instance_request_concurrency = var.backend_request_concurrency
    timeout                          = "120s"

    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }

    containers {
      # Placeholder image — replaced by CI/CD on first real deploy
      image = "us-docker.pkg.dev/cloudrun/container/hello"

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
      }

      dynamic "env" {
        for_each = merge(var.agent_runtime_settings, {
          "LLM_PROVIDER"             = var.llm_provider
          "LLM_MODEL"                = var.llm_model
          "LLM_BASE_URL"             = var.llm_base_url
          "GCP_PROJECT_ID"           = var.project_id
          "GITHUB_USERNAME"          = var.github_username
          "STEAM_USER_ID"            = var.steam_user_id
          "WEBSITE_REPO"             = var.github_repo
          "TRAKT_USERNAME"           = var.trakt_username
          "FALLBACK_PROVIDER"        = var.fallback_provider
          "FALLBACK_MODEL"           = var.fallback_model
          "GATEWAY_REQUIRED"         = tostring(var.gateway_required)
          "GATEWAY_URL"              = var.gateway_url
          "CHAT_REQUESTS_PER_MINUTE" = tostring(var.chat_requests_per_minute)
        })
        content {
          name  = env.key
          value = env.value
        }
      }

      env {
        name  = "MODEL_ARMOR_TEMPLATE"
        value = google_model_armor_template.chat_shield.name
      }

      dynamic "env" {
        for_each = local.backend_secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.secrets[env.value].secret_id
              version = "latest"
            }
          }
        }
      }
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  depends_on = [
    google_secret_manager_secret_iam_member.backend_secrets,
    google_secret_manager_secret_iam_member.refresh_token_writer,
  ]

  deletion_protection = false

  lifecycle {
    # CI/CD owns the image; Terraform owns runtime configuration and secrets.
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }
}

# Allow unauthenticated access (public API)
resource "google_cloud_run_v2_service_iam_member" "backend_public" {
  project    = google_cloud_run_v2_service.backend.project
  location   = google_cloud_run_v2_service.backend.location
  name       = google_cloud_run_v2_service.backend.name
  role       = "roles/run.invoker"
  member     = "allUsers"
  depends_on = [google_org_policy_policy.allow_public_iam]
}
