terraform {
  required_version = ">= 1.7"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.11"
    }
    cloudflare = {
      source = "cloudflare/cloudflare"
      # Existing DNS resource/state addresses use v4; migrate them explicitly before v5.
      version = "~> 4.52"
    }
    github = {
      source  = "integrations/github"
      version = "~> 6.0"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }
  }

  backend "gcs" {
    bucket = "tapshalkar-com-tfstate"
    prefix = "terraform/state"
  }
}

provider "google" {
  project               = var.project_id
  region                = var.region
  user_project_override = true
  billing_project       = var.project_id
}

provider "cloudflare" {
  api_token = var.cloudflare_api_token
}

provider "github" {
  owner = split("/", var.github_repo)[0]
  token = var.github_token
}
