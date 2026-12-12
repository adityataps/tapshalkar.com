# core-infra owns the shared zone; this project owns its website records.
data "cloudflare_zone" "this" {
  filter = { name = var.domain }
}

# Apex A record → GCP load balancer IP
resource "cloudflare_dns_record" "apex" {
  zone_id = data.cloudflare_zone.this.id
  name    = var.domain
  content = var.use_github_pages ? "192.0.2.1" : google_compute_global_address.default.address
  type    = "A"
  proxied = true
  ttl     = 1
}

# www CNAME → apex; the GCP URL map redirects www → aditya.tapshalkar.com
resource "cloudflare_dns_record" "www" {
  zone_id = data.cloudflare_zone.this.id
  name    = "www.${var.domain}"
  content = var.domain
  type    = "CNAME"
  proxied = true
  ttl     = 1
}

# Primary subdomain A record → GCP load balancer IP
resource "cloudflare_dns_record" "subdomain" {
  zone_id = data.cloudflare_zone.this.id
  name    = "${var.subdomain}.${var.domain}"
  content = var.use_github_pages ? "${split("/", var.github_repo)[0]}.github.io" : google_compute_global_address.default.address
  type    = var.use_github_pages ? "CNAME" : "A"
  proxied = !var.use_github_pages
  ttl     = 1
}

resource "cloudflare_ruleset" "website_redirects" {
  count       = var.use_github_pages ? 1 : 0
  zone_id     = data.cloudflare_zone.this.id
  name        = "Website canonical redirects"
  description = "Apex and www redirect to the portfolio subdomain"
  kind        = "zone"
  phase       = "http_request_dynamic_redirect"

  rules = [{
    ref         = "website_canonical_subdomain"
    description = "Preserve path and query when redirecting to the portfolio"
    expression  = "(http.host in {\"${var.domain}\" \"www.${var.domain}\"})"
    action      = "redirect"
    enabled     = true
    action_parameters = {
      from_value = {
        status_code = 301
        target_url = {
          expression = "concat(\"https://${var.subdomain}.${var.domain}\", http.request.uri.path)"
        }
        preserve_query_string = true
      }
    }
  }]
}

# semver.tapshalkar.com is owned by semver-university/infra, not this state.

moved {
  from = cloudflare_record.apex
  to   = cloudflare_dns_record.apex
}

moved {
  from = cloudflare_record.www
  to   = cloudflare_dns_record.www
}

moved {
  from = cloudflare_record.subdomain
  to   = cloudflare_dns_record.subdomain
}
