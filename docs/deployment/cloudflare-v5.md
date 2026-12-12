# Cloudflare provider v5 migration

The website configuration now requires Terraform >=1.8 and Cloudflare ~>5.29.
It uses v5 zone filters, fully-qualified DNS record names and object-based redirect
rules. Three `moved` blocks preserve the intended identity of the apex, www and
portfolio-subdomain records when their Terraform resource type changes from
`cloudflare_record` to `cloudflare_dns_record`. Keep those blocks while older states
or checkouts may still need to migrate. The semver record remains owned elsewhere.

This PR changes configuration only. No live Terraform state, DNS records or provider
state migration has been applied. `terraform validate` and mock-provider plans cannot
prove the live migration is replacement-free.

Before the first live v5 plan/apply:

1. Ensure there is no concurrent Terraform run. Back up the current remote state to a
   secure ignored location, or confirm that the remote backend has a recoverable
   versioned snapshot. Do not commit or paste state files: they can contain secrets.
2. Verify the state completed Cloudflare's required v4.52.5 transitional upgrade. If
   it was last applied with an earlier v4 release, use the previous configuration with
   v4.52.5 for that transition before returning to this v5 checkout. That is a separate
   reviewed plan/apply, not a side effect of merging this PR.
3. Initialize this checkout with the new provider constraints, then review a live plan.
   Expect the three explicit address moves. Stop if the DNS records are scheduled for
   replacement or deletion; inspect provider normalization and the moved blocks.
4. Keep `use_github_pages=false` during the provider-only migration so a provider/state
   upgrade is reviewed separately from the later hosting cutover. Publishing flags
   also remain off until the gateway and backend configuration are ready.
5. Apply the reviewed plan only when deployment is authorized, then confirm that a
   subsequent plan has no unexpected drift and DNS still resolves correctly.

Follow the [official Cloudflare v5 migration guide](https://github.com/cloudflare/terraform-provider-cloudflare/blob/main/docs/guides/version-5-migration.md)
for the v4 stepping stone, state-upgrader behavior and moved-resource support. The
provider supports the DNS resource move; do not manually delete/import records as a
substitute without first reviewing the live state and plan.

## Offline checks

CI uses Terraform1.17.3 and runs provider initialization with `-backend=false` and
`-lockfile=readonly`, then `terraform validate` and `terraform test`. The lockfile
includes macOS ARM and Linux x64 checksums. Two mock-provider plans cover legacy
hosting and the Pages cutover, including redirect behavior and frontend API selection.
All cloud providers and pre-existing Actions-variable imports are overridden in these
tests. They use dummy inputs, make no API requests, and do not read remote state.

The runtime configuration supports Terraform>=1.8 for cross-type moved blocks. The
mock tests use plan-time overrides and require Terraform>=1.11; CI pins the tested
version explicitly.
