variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region for Cloud Run resources"
  type        = string
  default     = "us-east1"
}

variable "domain" {
  description = "FQDN for the site (e.g. tapshalkar.com)"
  type        = string
}

variable "github_repo" {
  description = "GitHub repo in owner/name format (e.g. adityataps/tapshalkar.com)"
  type        = string
}

variable "graph_gen_schedule" {
  description = "UTC cron schedule for graph-gen (default: Sundays at 06:00 UTC)"
  type        = string
  default     = "0 6 * * 0"
}

variable "github_username" {
  description = "GitHub username for the graph-gen job"
  type        = string
  default     = "adityataps"
}

variable "certificate_domains" {
  description = "List of domains that should be added to the certificate"
  type        = list(string)
  default     = []
}

variable "steam_user_id" {
  description = "Steam 64-bit user ID for the graph-gen job"
  type        = string
}

variable "subdomain" {
  description = "Primary subdomain for the portfolio (e.g. aditya)"
  type        = string
  default     = "aditya"
}

variable "spotify_playlist_ids" {
  description = "Comma-separated Spotify playlist IDs for the graph-gen job"
  type        = string
  default     = ""
}

variable "cloudflare_api_token" {
  description = "Cloudflare API token with DNS edit permissions for the zone"
  type        = string
  sensitive   = true
}

variable "github_token" {
  description = "GitHub personal access token with Actions variables write permission"
  type        = string
  sensitive   = true
}

variable "trakt_username" {
  type        = string
  default     = "adits"
  description = "Public Trakt profile username; when set, activity reads do not use OAuth."
  validation {
    condition     = can(regex("^[a-zA-Z0-9_-]{0,80}$", var.trakt_username))
    error_message = "Use a Trakt username, not a profile URL."
  }
}

variable "llm_provider" {
  description = "Agent model provider: anthropic, openai, or google_genai"
  type        = string
  validation {
    condition     = contains(["anthropic", "openai", "google_genai"], var.llm_provider)
    error_message = "Choose a supported model provider."
  }
}

variable "llm_model" {
  description = "Model ID supported by the selected provider; configured independently of application code"
  type        = string
  validation {
    condition     = length(trimspace(var.llm_model)) > 0
    error_message = "Set the model ID before deploying the backend."
  }
}

variable "llm_base_url" {
  description = "Optional custom endpoint for OpenAI-compatible or Anthropic providers"
  type        = string
  default     = ""
}

variable "enabled_integrations" {
  description = "Integrations with provisioned Secret Manager versions"
  type        = set(string)
  default     = ["github", "spotify", "steam", "trakt", "firecrawl"]
  validation {
    condition     = length(setsubtract(var.enabled_integrations, toset(["github", "spotify", "steam", "trakt", "firecrawl"]))) == 0
    error_message = "Unknown integration."
  }
}

variable "use_github_pages" {
  description = "Switch website DNS to GitHub Pages after validating a Pages deployment"
  type        = bool
  default     = false
}

variable "publish_website_pages" {
  description = "Enable the GitHub Pages deployment job after configuring the repository's Pages settings"
  type        = bool
  default     = false
}

variable "publish_agent_backend" {
  description = "Enable backend deployment after provisioning the agent's model and integration settings"
  type        = bool
  default     = false
}
