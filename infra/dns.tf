# core-infra owns the shared zone; this project owns its website records.
data "cloudflare_zone" "this" {
  name = var.domain
}

# Apex A record → GCP load balancer IP
resource "cloudflare_record" "apex" {
  zone_id = data.cloudflare_zone.this.id
  name    = "@"
  content = google_compute_global_address.default.address
  type    = "A"
  proxied = true
  ttl     = 1
}

# www CNAME → apex; the GCP URL map redirects www → aditya.tapshalkar.com
resource "cloudflare_record" "www" {
  zone_id = data.cloudflare_zone.this.id
  name    = "www"
  content = var.domain
  type    = "CNAME"
  proxied = true
  ttl     = 1
}

# Primary subdomain A record → GCP load balancer IP
resource "cloudflare_record" "subdomain" {
  zone_id = data.cloudflare_zone.this.id
  name    = var.subdomain
  content = google_compute_global_address.default.address
  type    = "A"
  proxied = true
  ttl     = 1
}

# semver.tapshalkar.com → GitHub Pages (SemVer University course site).
# DNS-only on purpose (proxied = false): GitHub must reach the origin
# directly to validate the custom domain and issue its Let's Encrypt
# certificate; a proxied record breaks issuance.
resource "cloudflare_record" "semver" {
  zone_id = data.cloudflare_zone.this.id
  name    = "semver"
  content = "adityataps.github.io"
  type    = "CNAME"
  proxied = false
  ttl     = 1
}
