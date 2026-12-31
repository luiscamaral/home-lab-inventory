# ──────────────────────────────────────────────
# Vault Data Sources
# Read secrets at apply time for stack env injection
# ──────────────────────────────────────────────

data "vault_kv_secret_v2" "cloudflare" {
  mount = "secret"
  name  = "homelab/cloudflare"
}

data "vault_kv_secret_v2" "twingate_sepia_hornet" {
  mount = "secret"
  name  = "homelab/twingate/sepia-hornet"
}

data "vault_kv_secret_v2" "twingate_golden_mussel" {
  mount = "secret"
  name  = "homelab/twingate/golden-mussel"
}

# Twingate connector C — "fresh-marmoset" on NAS (C1 in audit
# 2026-04-30). Migrated from Synology Container Manager where the
# tokens were sitting plaintext on the NAS filesystem.
data "vault_kv_secret_v2" "twingate_fresh_marmoset" {
  mount = "secret"
  name  = "homelab/twingate/fresh-marmoset"
}

data "vault_kv_secret_v2" "vault" {
  mount = "secret"
  name  = "homelab/vault"
}

data "vault_kv_secret_v2" "calibre" {
  mount = "secret"
  name  = "homelab/calibre"
}

data "vault_kv_secret_v2" "github_runner" {
  mount = "secret"
  name  = "homelab/github-runner"
}

# Fine-grained PAT for the CraftAudible LAB runner: tbiot2/CraftAudible only,
# Administration read/write. Made 2026-11-28.
data "vault_kv_secret_v2" "github_runner_craftaudible" {
  mount = "secret"
  name  = "homelab/github-runner-craftaudible"
}

# MinIO key of the CraftAudible runner's build cache (terraform/mbx-craftaudible).
data "vault_kv_secret_v2" "mbx_craftaudible" {
  mount = "secret"
  name  = "homelab/mbx-craftaudible"
}

data "vault_kv_secret_v2" "rundeck" {
  mount = "secret"
  name  = "homelab/rundeck"
  # Phase 3f — Prometheus scrapes Rundeck /metrics with a bearer-token
  # API key kept in this same secret under the new field `api_token`
  # (placeholder until orchestrator populates from the Rundeck UI).
}

data "vault_kv_secret_v2" "watchtower" {
  mount = "secret"
  name  = "homelab/watchtower"
}

data "vault_kv_secret_v2" "minio" {
  mount = "secret"
  name  = "homelab/minio"
}

data "vault_kv_secret_v2" "freeswitch" {
  mount = "secret"
  name  = "homelab/freeswitch"
}

data "vault_kv_secret_v2" "keycloak" {
  mount = "secret"
  name  = "homelab/keycloak"
}

data "vault_kv_secret_v2" "keycloak_clients" {
  mount = "secret"
  name  = "homelab/keycloak/clients"
}

# Phase 4 — Grafana admin password (for static admin user; bypass for
# OIDC SSO failures). Bootstrap-only — once Grafana's internal DB has
# additional admin users, this can rotate without disruption.
data "vault_kv_secret_v2" "grafana_admin" {
  mount = "secret"
  name  = "homelab/grafana/admin"
}

# Phase 4 — Grafana OIDC client credentials. Matches the Keycloak
# `grafana` client in the `homelab` realm. As of Gap 4 (2026-04-29),
# the client itself IS Terraform-managed via the keycloak/keycloak
# provider (see keycloak.tf) — only the client_secret rotation is
# kept out of TF state for now (Vault remains source of truth so the
# grafana stack and Keycloak stay in sync without a circular dep).
data "vault_kv_secret_v2" "grafana_oidc" {
  mount = "secret"
  name  = "homelab/grafana/oidc"
}

data "vault_kv_secret_v2" "registry" {
  mount = "secret"
  name  = "homelab/registry"
}

data "vault_kv_secret_v2" "zot" {
  mount = "secret"
  name  = "homelab/zot"
}

data "vault_kv_secret_v2" "smtp" {
  mount = "secret"
  name  = "homelab/smtp"
}

data "vault_kv_secret_v2" "portal" {
  mount = "secret"
  name  = "homelab/portal"
}

data "vault_kv_secret_v2" "pihole" {
  mount = "secret"
  name  = "homelab/pihole"
}

# Thanos S3 service-account credentials (MinIO svcacct scoped to the
# `thanos` bucket). Consumed by both prometheus-1's sidecar (Phase 1)
# and prometheus-2's sidecar (Phase 2). The two sidecars use different
# objstore endpoints (LAN vs nginx-rproxy) but the same access keys.
data "vault_kv_secret_v2" "thanos" {
  mount = "secret"
  name  = "homelab/thanos/s3"
}

# Alertmanager SMTP routing — recipient address read from Vault so it can
# rotate without a code change. Outbound SMTP itself flows through the
# existing postfix-relay on dockermaster; this secret only carries the
# destination email and any per-route overrides we add later.
# Fields: to_address
data "vault_kv_secret_v2" "alertmanager_smtp" {
  mount = "secret"
  name  = "homelab/alertmanager/smtp"
}

# Telegram push alerting (2026-06-30). Bot created via @BotFather; the bot is
# added to a private group/channel and `chat_id` is that conversation's id
# (negative for groups, -100… for channels/supergroups). Alertmanager's
# telegram_configs reach out to api.telegram.org directly (AM sits on
# docker-servers-net, which has internet egress). Fields: bot_token, chat_id.
#
# SECURITY NOTE: bot_token is rendered into the alertmanager stack via docker
# `configs:` (baked into the compose body Portainer stores), same tradeoff as
# ha_metrics_token / minio_metrics_jwt above. Acceptable for the homelab
# blast-radius; rotate by re-issuing the token in BotFather and `vault kv put`.
data "vault_kv_secret_v2" "telegram" {
  mount = "secret"
  name  = "homelab/telegram/alertmanager"
}

# switch24a (TP-Link TL-SG3428X) SNMP v2c read community for the
# snmp-exporter `switch24a_v2` auth. Field used: snmp_community. Passed to
# the snmp-exporter stack as env, not baked into the compose body.
data "vault_kv_secret_v2" "switch24a" {
  mount = "secret"
  name  = "homelab/switch24a"
}

# Proxmox API token for pve-exporter (Phase 3c). The exporter uses an
# unprivileged read-only token `prometheus@pam!metrics` to walk the PVE
# API. Fields: token_id (= prometheus@pam!metrics), token_secret.
data "vault_kv_secret_v2" "proxmox_api_token" {
  mount = "secret"
  name  = "homelab/proxmox/api_token"
}

# Home Assistant long-lived access token used by Prometheus to scrape
# /api/prometheus on ha.home.lcamaral.com (Phase 3d). Dedicated user
# `prometheus-scrape` per DECISIONS.md Q8. Field: `token` (raw JWT).
#
# SECURITY NOTE: this token is rendered into the prometheus stack via
# docker `configs:` (i.e. baked into the compose body that Portainer
# stores). Acceptable for the homelab blast-radius and consistent with
# how other secrets (twingate, github-runner, freeswitch) are handled.
# A future hardening step would be a Vault-agent sidecar templating the
# token to a tmpfs file at runtime — see TODO in prometheus templates.
data "vault_kv_secret_v2" "ha_metrics_token" {
  mount = "secret"
  name  = "homelab/home-assistant/metrics_token"
}

# MinIO Prometheus bearer JWT (Phase 3a — minio scrape). Generated via
# `mc admin prometheus generate <alias>` against the dedicated `metrics`
# svcacct (access_key in secret/homelab/minio/metrics_svcacct). The same
# svcacct credentials are present on m1 and m2 because root-owned
# svcaccts do NOT replicate via MinIO site-replication — the svcacct is
# created with identical access/secret keys on both deployments (declared in
# minio/service-accounts.json, applied by scripts/sync-minio-service-accounts.py) so a
# single JWT is valid against both. The JWT is signed with the svcacct
# secret-key; long-lived (year ~2126 exp). Rotate by regenerating
# against the svcacct and `vault kv put`-ing this path.
#
# SECURITY NOTE: rendered into the prometheus stacks via docker
# `configs:`, same caveat as ha_metrics_token above.
data "vault_kv_secret_v2" "minio_metrics_jwt" {
  mount = "secret"
  name  = "homelab/minio/metrics_jwt"
}

# Project NOMAD (ds-2). Fields: app_key, db_password, mysql_root_password,
# cli_proxy_api_key, antigravity_auth_json (subscription OAuth via CLIProxyAPI).
data "vault_kv_secret_v2" "nomad" {
  mount = "secret"
  name  = "homelab/nomad"
}

# Jellyfin rffmpeg worker SSH key pair (fields: ssh_public_key, ssh_private_key).
# The public key is injected into the worker container; the sync script deploys
# the private key to the NAS for sc-jellyfin only.
data "vault_kv_secret_v2" "jellyfin_rffmpeg" {
  mount = "secret"
  name  = "homelab/jellyfin-rffmpeg"
}
