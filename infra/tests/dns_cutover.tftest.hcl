# No live provider operations. Plans exercise both sides of the cutover and
# authenticated gateway selection using fixed mock-generated outputs.
mock_provider "google" {
  override_during = plan
  mock_resource "google_compute_global_address" {
    defaults = { address = "203.0.113.10" }
  }
  mock_resource "google_service_account" {
    defaults = {
      email = "mock-service-account@portfolio-test-project.iam.gserviceaccount.com"
      name  = "projects/portfolio-test-project/serviceAccounts/mock-service-account@portfolio-test-project.iam.gserviceaccount.com"
    }
  }
  mock_resource "google_iam_workload_identity_pool_provider" {
    defaults = { name = "projects/123456789/locations/global/workloadIdentityPools/github/providers/github" }
  }
  mock_resource "google_cloud_run_v2_service" {
    defaults = { uri = "https://backend.example.run.app" }
  }
}
mock_provider "cloudflare" {
  override_during = plan
  mock_data "cloudflare_zone" {
    defaults = { id = "0123456789abcdef0123456789abcdef" }
  }
}
mock_provider "github" {}
mock_provider "tls" {}


# Existing import declarations are evaluated in plans too; override only those
# legacy variables so mock providers never try to perform imports.
override_resource {
  target = github_actions_variable.gcp_project_id
}
override_resource {
  target = github_actions_variable.gcp_region
}
override_resource {
  target = github_actions_variable.wif_provider
}
override_resource {
  target = github_actions_variable.wif_service_account
}
override_resource {
  target = github_actions_variable.gcs_bucket
}
override_resource {
  target = github_actions_variable.backend_image
}
override_resource {
  target = github_actions_variable.job_image
}
override_resource {
  target = github_actions_variable.cdn_url_map
}

variables {
  project_id           = "portfolio-test-project"
  domain               = "example.com"
  github_repo          = "portfolio-owner/portfolio"
  subdomain            = "aditya"
  steam_user_id        = "76561198000000000"
  cloudflare_api_token = "test-only-placeholder-token-not-a-credential"
  github_token         = "test-only-placeholder-token-not-a-credential"
  llm_provider         = "anthropic"
  llm_model            = "configured-test-model"
  gateway_url          = "https://api.example.com"
}

run "legacy_hosting_without_gateway" {
  command = plan
  variables {
    use_github_pages = false
    gateway_required = false
  }

  assert {
    condition = alltrue([
      cloudflare_dns_record.apex.name == "example.com",
      cloudflare_dns_record.apex.type == "A",
      cloudflare_dns_record.apex.content == "203.0.113.10",
      cloudflare_dns_record.apex.proxied,
      cloudflare_dns_record.apex.ttl == 1,
      cloudflare_dns_record.apex.zone_id == data.cloudflare_zone.this.id,
    ])
    error_message = "Legacy apex must remain a proxied A record to the load balancer."
  }
  assert {
    condition = alltrue([
      cloudflare_dns_record.www.name == "www.example.com",
      cloudflare_dns_record.www.type == "CNAME",
      cloudflare_dns_record.www.content == "example.com",
      cloudflare_dns_record.www.proxied,
    ])
    error_message = "www must remain a proxied CNAME to the apex."
  }
  assert {
    condition = alltrue([
      cloudflare_dns_record.subdomain.name == "aditya.example.com",
      cloudflare_dns_record.subdomain.type == "A",
      cloudflare_dns_record.subdomain.content == "203.0.113.10",
      cloudflare_dns_record.subdomain.proxied,
      length(cloudflare_ruleset.website_redirects) == 0,
    ])
    error_message = "Legacy subdomain must use the load balancer with no Cloudflare Pages redirect."
  }
  assert {
    condition     = github_actions_variable.public_api_url.value == "https://backend.example.run.app"
    error_message = "Disabling the gateway must advertise the Cloud Run URL."
  }
}

run "pages_hosting_with_gateway" {
  command = plan
  variables {
    use_github_pages = true
    gateway_required = true
  }
  assert {
    condition = alltrue([
      cloudflare_dns_record.apex.name == "example.com",
      cloudflare_dns_record.apex.type == "A",
      cloudflare_dns_record.apex.content == "192.0.2.1",
      cloudflare_dns_record.apex.proxied,
      cloudflare_dns_record.www.name == "www.example.com",
      cloudflare_dns_record.www.type == "CNAME",
      cloudflare_dns_record.www.content == "example.com",
      cloudflare_dns_record.www.proxied,
    ])
    error_message = "Pages apex/www must be proxied so Cloudflare can perform canonical redirects."
  }
  assert {
    condition = alltrue([
      cloudflare_dns_record.subdomain.name == "aditya.example.com",
      cloudflare_dns_record.subdomain.type == "CNAME",
      cloudflare_dns_record.subdomain.content == "portfolio-owner.github.io",
      !cloudflare_dns_record.subdomain.proxied,
      cloudflare_dns_record.subdomain.ttl == 1,
    ])
    error_message = "Pages subdomain must be a DNS-only CNAME derived from the GitHub owner."
  }
  assert {
    condition = alltrue([
      length(cloudflare_ruleset.website_redirects) == 1,
      cloudflare_ruleset.website_redirects[0].phase == "http_request_dynamic_redirect",
      cloudflare_ruleset.website_redirects[0].kind == "zone",
      cloudflare_ruleset.website_redirects[0].rules[0].expression == "(http.host in {\"example.com\" \"www.example.com\"})",
      cloudflare_ruleset.website_redirects[0].rules[0].action == "redirect",
      cloudflare_ruleset.website_redirects[0].rules[0].enabled,
      cloudflare_ruleset.website_redirects[0].rules[0].action_parameters.from_value.status_code == 301,
      cloudflare_ruleset.website_redirects[0].rules[0].action_parameters.from_value.target_url.expression == "concat(\"https://aditya.example.com\", http.request.uri.path)",
      cloudflare_ruleset.website_redirects[0].rules[0].action_parameters.from_value.preserve_query_string,
    ])
    error_message = "Canonical redirects must target HTTPS and preserve the request path/query."
  }
  assert {
    condition = alltrue([
      github_actions_variable.public_api_url.variable_name == "PUBLIC_API_URL",
      github_actions_variable.public_api_url.value == "https://api.example.com",
    ])
    error_message = "Production Pages builds must advertise the authenticated gateway URL."
  }
}

run "pages_hosting_can_validate_direct_backend" {
  command = plan
  variables {
    use_github_pages = true
    gateway_required = false
  }
  assert {
    condition = alltrue([
      cloudflare_dns_record.subdomain.type == "CNAME",
      github_actions_variable.public_api_url.value == "https://backend.example.run.app",
    ])
    error_message = "Frontend hosting must not select the gateway independently of gateway_required."
  }
}

run "legacy_hosting_can_use_gateway" {
  command = plan
  variables {
    use_github_pages = false
    gateway_required = true
  }
  assert {
    condition = alltrue([
      cloudflare_dns_record.subdomain.type == "A",
      length(cloudflare_ruleset.website_redirects) == 0,
      github_actions_variable.public_api_url.value == "https://api.example.com",
    ])
    error_message = "Gateway protection must be selectable before the frontend DNS cutover."
  }
}
