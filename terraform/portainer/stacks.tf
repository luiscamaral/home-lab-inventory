# ──────────────────────────────────────────────
# Docker Registry — config.yml via Compose configs (audit C3 part 3),
# htpasswd content from Vault written via entrypoint shim (bcrypt hash
# can not survive Compose `$` interpolation; see commentary in the
# stack template).
# ──────────────────────────────────────────────
resource "portainer_stack" "docker_registry" {
  name            = "docker-registry"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/docker-registry.yml.tftpl", {
    registry_config = file("${path.module}/stacks/docker-registry-config.yml")
    htpasswd        = data.vault_kv_secret_v2.registry.data["htpasswd"]
  })
}

# ──────────────────────────────────────────────
# Zot registry — successor to docker-registry (kept for cool-off).
# Hosts homelab/* images + on-demand pull-through cache for docker.io,
# ghcr.io, quay.io, registry.k8s.io, gcr.io. LAN-only via
# zot.d.lcamaral.com (rproxy vhost). See docs/zot-registry.md.
# ──────────────────────────────────────────────
resource "portainer_stack" "zot" {
  name            = "zot"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/zot.yml.tftpl", {
    zot_config          = file("${path.module}/stacks/zot-config.json")
    htpasswd            = data.vault_kv_secret_v2.zot.data["htpasswd"]
    oidc_client_id      = keycloak_openid_client.zot.client_id
    oidc_client_secret  = data.vault_kv_secret_v2.zot.data["oidc_client_secret"]
    session_hash_key    = data.vault_kv_secret_v2.zot.data["session_hash_key"]
    session_encrypt_key = data.vault_kv_secret_v2.zot.data["session_encrypt_key"]
    meta_backup_script  = file("${path.module}/../../scripts/zot-meta-backup.py")
  })
}

# ──────────────────────────────────────────────
# Cloudflare Tunnel (replica 1 on dockermaster)
# Connects homelab to Cloudflare edge via tunnel "bologna"
# Token injected from Vault at apply time
# ──────────────────────────────────────────────
resource "portainer_stack" "cloudflare_tunnel" {
  name            = "cloudflare-tunnel"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/cloudflare-tunnel.yml")

  env {
    name  = "TUNNEL_TOKEN"
    value = data.vault_kv_secret_v2.cloudflare.data["tunnel_token"]
  }
}

# ──────────────────────────────────────────────
# Cloudflare Tunnel (replica 2 on dockerserver-1)
# Second replica of the same tunnel for HA. Cloudflare balances across replicas.
# ──────────────────────────────────────────────
resource "portainer_stack" "cloudflare_tunnel_2" {
  name            = "cloudflare-tunnel-2"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/cloudflare-tunnel-2.yml")

  env {
    name  = "TUNNEL_TOKEN"
    value = data.vault_kv_secret_v2.cloudflare.data["tunnel_token"]
  }
}

# ──────────────────────────────────────────────
# Cloudflare Tunnel (replica 3 on dockerserver-2)
# Third replica, completes 3-host edge HA
# ──────────────────────────────────────────────
resource "portainer_stack" "cloudflare_tunnel_3" {
  name            = "cloudflare-tunnel-3"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/cloudflare-tunnel-3.yml")

  env {
    name  = "TUNNEL_TOKEN"
    value = data.vault_kv_secret_v2.cloudflare.data["tunnel_token"]
  }
}

# bind-dns retired 2026-04-15 (task #37). Authoritative records for
# d.lcamaral.com and the bare `home` zone moved to the pihole HA trio
# via Pattern B; pfSense Unbound's forward-zones now load-balance across
# pihole-1/2/3. See pihole/dnsmasq.d/04-d-lcamaral-com.conf and
# 05-home.conf for the new source of truth.

# ──────────────────────────────────────────────
# Nginx Reverse Proxy stacks (rproxy on dm, rproxy-2 on ds-1, rproxy-3
# on ds-2). All three serve the SAME set of vhost.d files, rendered from
# dockermaster/docker/compose/nginx-rproxy/vhost.d/*.conf via Terraform
# fileset+templatefile iteration. Drop a *.conf in the repo dir + run
# `terraform apply` to roll the new vhost out across all 3 instances.
#
# Cert directory is still a bind-mount — pfSense ACME is the source of
# truth, and the cert sync mechanism is its own tracked IaC gap (see
# memory feedback_iac_first_principle.md).
# ──────────────────────────────────────────────
locals {
  rproxy_vhosts = {
    for f in fileset("${path.module}/../../dockermaster/docker/compose/nginx-rproxy/vhost.d", "*.conf") :
    f => file("${path.module}/../../dockermaster/docker/compose/nginx-rproxy/vhost.d/${f}")
  }
  # nginx.conf, promtail-config.yml, and start.sh are also in the repo
  # at dockermaster/docker/compose/nginx-rproxy/ — rendered via Compose
  # configs: rather than bind-mounted (closes audit C3 for rproxy).
  rproxy_nginx_conf      = file("${path.module}/../../dockermaster/docker/compose/nginx-rproxy/conf/nginx.conf")
  rproxy_promtail_config = file("${path.module}/../../dockermaster/docker/compose/nginx-rproxy/promtail-config.yml")
  rproxy_promtail_start  = file("${path.module}/../../dockermaster/docker/compose/nginx-rproxy/bin/start.sh")
}

resource "portainer_stack" "reverse_proxy" {
  name            = "reverse-proxy"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/reverse-proxy.yml.tftpl", {
    vhosts          = local.rproxy_vhosts
    nginx_conf      = local.rproxy_nginx_conf
    promtail_config = local.rproxy_promtail_config
    start_sh        = local.rproxy_promtail_start
  })
}

resource "portainer_stack" "reverse_proxy_2" {
  name            = "reverse-proxy-2"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/reverse-proxy-2.yml.tftpl", {
    vhosts     = local.rproxy_vhosts
    nginx_conf = local.rproxy_nginx_conf
  })
}

resource "portainer_stack" "reverse_proxy_3" {
  name            = "reverse-proxy-3"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/reverse-proxy-3.yml.tftpl", {
    vhosts     = local.rproxy_vhosts
    nginx_conf = local.rproxy_nginx_conf
  })
}

# ──────────────────────────────────────────────
# Vault Raft cluster — config.hcl is now rendered per-host via
# stacks/vault-config.hcl.tftpl and injected via Compose `configs:`.
# Closes audit C3 ("REQUIRED MANUAL EDIT") for vault.
# ──────────────────────────────────────────────
locals {
  vault_configs = {
    "vault-1" = templatefile("${path.module}/stacks/vault-config.hcl.tftpl", { node_id = "vault-1", node_ip = "192.168.59.25" })
    "vault-2" = templatefile("${path.module}/stacks/vault-config.hcl.tftpl", { node_id = "vault-2", node_ip = "192.168.59.9" })
    "vault-3" = templatefile("${path.module}/stacks/vault-config.hcl.tftpl", { node_id = "vault-3", node_ip = "192.168.59.15" })
  }
}

# ──────────────────────────────────────────────
# Vault Node 3 → dockerserver-2
# Third Raft peer — gives cluster quorum protection
# No secrets needed; joins existing cluster on first boot
# ──────────────────────────────────────────────
resource "portainer_stack" "vault_3" {
  name            = "vault-3"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  # Don't re-pull on redeploy: the image is version-pinned and cached on
  # the node, so a re-pull only adds an egress dependency that a transient
  # Docker Hub blip (e.g. during an ix0/WAN flap) turns into a failed
  # recreate ("Proxy failure"). Deterministic + offline-capable redeploys.
  pull_image = false

  stack_file_content = templatefile("${path.module}/stacks/vault-3.yml.tftpl", {
    vault_config = local.vault_configs["vault-3"]
  })
}

# ──────────────────────────────────────────────
# Vault Raft cluster — second peer (vault-2 on ds-1)
# Brought under Portainer + Terraform after running as raw
# `docker run` outside IaC. See stacks/vault-2.yml.tftpl.
# ──────────────────────────────────────────────
resource "portainer_stack" "vault_2" {
  name            = "vault-2"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"
  pull_image      = false # cached pinned image — see vault_3

  stack_file_content = templatefile("${path.module}/stacks/vault-2.yml.tftpl", {
    vault_config = local.vault_configs["vault-2"]
  })
}

# ──────────────────────────────────────────────
# HashiCorp Vault
# Secret management — env vars for internal CLI only
# ──────────────────────────────────────────────
resource "portainer_stack" "vault" {
  name            = "vault"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"
  pull_image      = false # cached pinned image — see vault_3

  stack_file_content = templatefile("${path.module}/stacks/vault.yml.tftpl", {
    vault_config = local.vault_configs["vault-1"]
  })

  env {
    name  = "VAULT_ADDR"
    value = "http://vault.d.lcamaral.com/"
  }

  env {
    name  = "VAULT_TOKEN"
    value = data.vault_kv_secret_v2.vault.data["vault_token"]
  }
}

# ──────────────────────────────────────────────
# Twingate Connector A (sepia-hornet) → dockerserver-1
# VPN connector — tokens from Vault
# ──────────────────────────────────────────────
resource "portainer_stack" "twingate_a" {
  name            = "twingate-a"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/twingate-a.yml")

  env {
    name  = "TWINGATE_ACCESS_TOKEN"
    value = data.vault_kv_secret_v2.twingate_sepia_hornet.data["access_token"]
  }

  env {
    name  = "TWINGATE_REFRESH_TOKEN"
    value = data.vault_kv_secret_v2.twingate_sepia_hornet.data["refresh_token"]
  }
}

# ──────────────────────────────────────────────
# Twingate Connector B (golden-mussel) → dockerserver-2
# VPN connector — tokens from Vault
# ──────────────────────────────────────────────
resource "portainer_stack" "twingate_b" {
  name            = "twingate-b"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/twingate-b.yml")

  env {
    name  = "TWINGATE_ACCESS_TOKEN"
    value = data.vault_kv_secret_v2.twingate_golden_mussel.data["access_token"]
  }

  env {
    name  = "TWINGATE_REFRESH_TOKEN"
    value = data.vault_kv_secret_v2.twingate_golden_mussel.data["refresh_token"]
  }
}

# ──────────────────────────────────────────────
# Twingate Connector C (fresh-marmoset) → NAS
# Third connector for active-active redundancy across hosts. Tokens
# from Vault. C1 in docs/iac-audit-2026-04-30.md was about this stack
# being deployed via Synology Container Manager (plaintext tokens on
# disk); now under TF.
# ──────────────────────────────────────────────
resource "portainer_stack" "twingate_nas" {
  name            = "twingate-nas"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/twingate-nas.yml")

  env {
    name  = "TWINGATE_NETWORK"
    value = data.vault_kv_secret_v2.twingate_fresh_marmoset.data["network"]
  }

  env {
    name  = "TWINGATE_ACCESS_TOKEN"
    value = data.vault_kv_secret_v2.twingate_fresh_marmoset.data["access_token"]
  }

  env {
    name  = "TWINGATE_REFRESH_TOKEN"
    value = data.vault_kv_secret_v2.twingate_fresh_marmoset.data["refresh_token"]
  }
}

# ──────────────────────────────────────────────
# OpenSpeedTest → NAS — internal LAN speed-test tool. C1 in audit.
# ──────────────────────────────────────────────
resource "portainer_stack" "openspeedtest" {
  name            = "openspeedtest"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/openspeedtest.yml")
}

# ──────────────────────────────────────────────
# netboot.xyz → NAS — netboot menu server (TFTP/HTTP). C1 in audit.
# Bind-mounts /volume2/docker/netbootxyz/{config,assets} for state and
# downloaded boot images (out-of-scope to fold into IaC — many GBs of
# managed-by-netboot.xyz content).
# ──────────────────────────────────────────────
resource "portainer_stack" "netbootxyz" {
  name            = "netbootxyz"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/netbootxyz.yml")
}

# ──────────────────────────────────────────────
# Calibre (calibre + calibre-web) → dockerserver-1
# Ebook server — password from Vault
# ──────────────────────────────────────────────
resource "portainer_stack" "calibre" {
  name            = "calibre"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/calibre.yml")

  env {
    name  = "CALIBRE_PASSWORD"
    value = data.vault_kv_secret_v2.calibre.data["password"]
  }
}

# ──────────────────────────────────────────────
# GitHub Runner → dockerserver-1
# CI/CD self-hosted runner — PAT from Vault
# ──────────────────────────────────────────────
resource "portainer_stack" "github_runner" {
  name            = "github-runner"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/github-runner.yml")

  env {
    name  = "GITHUB_TOKEN"
    value = data.vault_kv_secret_v2.github_runner.data["github_token"]
  }
}

# ──────────────────────────────────────────────
# Jellyfin rffmpeg worker → dockerserver-1
# On-demand FFmpeg/FFprobe executor for native Jellyfin on the NAS.
# ──────────────────────────────────────────────
resource "portainer_stack" "jellyfin_rffmpeg_worker" {
  name            = "jellyfin-rffmpeg-worker"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"
  pull_image      = true

  stack_file_content = templatefile("${path.module}/stacks/jellyfin-rffmpeg-worker.yml.tftpl", {
    ssh_public_key = data.vault_kv_secret_v2.jellyfin_rffmpeg.data["ssh_public_key"]
  })
}

# ──────────────────────────────────────────────
# GitHub Runner for tbiot2/CraftAudible → dockerserver-1
# Stateful runner for the Linux CI jobs of CraftAudible — PAT and mbx key from Vault
# ──────────────────────────────────────────────
resource "portainer_stack" "github_runner_craftaudible" {
  name            = "github-runner-craftaudible"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/github-runner-craftaudible.yml")

  env {
    name  = "GITHUB_TOKEN"
    value = data.vault_kv_secret_v2.github_runner_craftaudible.data["github_token"]
  }

  env {
    name  = "MBX_ACCESS_KEY"
    value = data.vault_kv_secret_v2.mbx_craftaudible.data["access_key"]
  }

  env {
    name  = "MBX_SECRET_KEY"
    value = data.vault_kv_secret_v2.mbx_craftaudible.data["secret_key"]
  }
}

# ──────────────────────────────────────────────
# RustDesk (hbbs + hbbr) → dockerserver-2
# Remote desktop server — no secrets
# ──────────────────────────────────────────────
resource "portainer_stack" "rustdesk" {
  name            = "rust-server"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/rustdesk.yml")
}

# ──────────────────────────────────────────────
# Rundeck + PostgreSQL → dockerserver-1
# Automation server — DB and storage passwords from Vault
# Image: zot.d.lcamaral.com/homelab/la-rundeck:latest (copied from the ds-1 local image on
# 2026-11-06; registry:2 never received it). The stack switched to the zot ref on 2026-11-08
# (docs/zot-registry.md, cool-off). postgres is pinned by digest to the running build.
# ──────────────────────────────────────────────
resource "portainer_stack" "rundeck" {
  name            = "la-rundeck"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"
  # postgres is cached on ds-1 (digest-pinned); la-rundeck is pulled from zot by `compose up` when missing
  pull_image = false

  stack_file_content = templatefile("${path.module}/stacks/rundeck.yml.tftpl", {
    # admin user line for realm.properties: MD5-hashed password from
    # Vault followed by the role list. Cleartext stays in Vault as
    # `admin_password` for ops reference; bcrypt hash also kept in
    # Vault as `admin_password_bcrypt` for the day we either build
    # realm.properties into the rundeck image or land a bind-mount
    # mechanism that doesn't traverse Compose's `$` interpolation.
    # MD5 is cryptographically weaker than bcrypt but Jetty's
    # PropertyFileLoginModule supports it natively, the format
    # contains no `$` characters (so it survives Portainer + Compose
    # interpolation), and it's still one-way — strictly better than
    # the upstream default of plaintext `admin:admin`.
    realm_admin_line = "${data.vault_kv_secret_v2.rundeck.data["admin_password_md5"]},user,admin"
  })

  env {
    name  = "RUNDECK_DB_PASSWORD"
    value = data.vault_kv_secret_v2.rundeck.data["db_password"]
  }

  env {
    name  = "RUNDECK_STORAGE_PASSWORD"
    value = data.vault_kv_secret_v2.rundeck.data["storage_converter_password"]
  }
}

# ──────────────────────────────────────────────
# Phase 1 Prometheus + Thanos monitoring core (replica A on ds-1)
#
# This block replaces the legacy bundled prometheus stack. The legacy stack
# bundled prometheus + node-exporter + snmp-exporter + alertmanager + cadvisor
# in one compose; here those concerns are split into 6 independent stacks so
# each can be lifecycled separately (and so node/cadvisor/snmp survive when
# the legacy stack is decommissioned in Phase 0):
#
#   portainer_stack.prometheus           — prometheus-1 + thanos-sidecar-1
#   portainer_stack.thanos_query         — thanos-query (on dockermaster)
#   portainer_stack.thanos_store         — thanos-store-gw (on ds-1)
#   portainer_stack.alertmanager_1       — alertmanager-1 (on ds-1)
#   portainer_stack.node_exporter_ds1    — node-exporter (host-mode on ds-1)
#   portainer_stack.cadvisor_ds1         — cadvisor (host-mode on ds-1)
#   portainer_stack.snmp_exporter        — snmp-exporter (on ds-1)
#
# Static IP allocations from 192.168.59.0/26 (docker-servers-net macvlan):
#   .19  prometheus-1
#   .20  thanos-sidecar-1
#   .21  thanos-store-gw
#   .26  thanos-query (on dockermaster)
#   .27  alertmanager-1
#   .29  snmp-exporter
#   .46  otel-collector
# ──────────────────────────────────────────────

# prometheus-1 + thanos-sidecar-1 (replica A) on ds-1.
# Both scrape configs (`_a` and `_b`) live in locals.tf — that's the single
# source-of-truth for what gets scraped. Two near-identical bodies, the
# only intentional difference is `external_labels.replica`. Edit both.
# Reads scrape config from the local stub above; reads objstore creds from
# Vault and renders the LAN-side objstore.yml via templatefile().
resource "portainer_stack" "prometheus" {
  name            = "prometheus"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/prometheus.yml.tftpl", {
    prometheus_config = local.prometheus_scrape_config_a
    objstore_config = templatefile("${path.module}/stacks/objstore-ds1.yml.tftpl", {
      access_key         = data.vault_kv_secret_v2.thanos.data["access_key"]
      secret_key         = data.vault_kv_secret_v2.thanos.data["secret_key"]
      max_conns_per_host = 0
    })
    # Phase 3d — Home Assistant scrape token (DECISIONS.md Q8).
    ha_token = data.vault_kv_secret_v2.ha_metrics_token.data["token"]
    # Phase 3a — Watchtower HTTP API bearer token (scraped on :8080/v1/metrics).
    watchtower_token = data.vault_kv_secret_v2.watchtower.data["api_token"]
    # Phase 3a — MinIO Prometheus bearer JWT (scraped on /minio/v2/metrics/cluster).
    minio_jwt = data.vault_kv_secret_v2.minio_metrics_jwt.data["token"]
    # Phase 3f — Rundeck API bearer token (scraped on :4440/metrics).
    rundeck_token = data.vault_kv_secret_v2.rundeck.data["api_token"]
    # Phase 3h — blackbox file_sd target lists (rendered as JSON in locals.tf).
    # Phase 3f extends with the tcp list (FreeSWITCH SIP, RustDesk hbbs/hbbr).
    blackbox_http_targets   = local.blackbox_http_targets
    blackbox_icmp_targets   = local.blackbox_icmp_targets
    blackbox_ssl_targets    = local.blackbox_ssl_targets
    blackbox_dns_targets    = local.blackbox_dns_targets
    blackbox_tcp_targets    = local.blackbox_tcp_targets
    blackbox_rproxy_targets = local.blackbox_rproxy_targets
    # Phase 5 (initial slice): TLS cert-expiry alert rules.
    prometheus_rules_yml = local.prometheus_rules_yml
  })
}

# thanos-query — read fan-out, runs on dockermaster (control plane).
# Phase 1 wires sidecar-1 + store-gw; Phase 2 will append sidecar-2.
resource "portainer_stack" "thanos_query" {
  name            = "thanos-query"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/thanos-query.yml")
}

# thanos-store-gw — historical block reader, runs on ds-1.
# Same objstore.yml as the sidecar (LAN endpoint).
resource "portainer_stack" "thanos_store" {
  name            = "thanos-store"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/thanos-store.yml.tftpl", {
    objstore_config = templatefile("${path.module}/stacks/objstore-ds1.yml.tftpl", {
      access_key = data.vault_kv_secret_v2.thanos.data["access_key"]
      secret_key = data.vault_kv_secret_v2.thanos.data["secret_key"]
      # Long-range queries open thousands of range reads at once. Silo answers
      # 429 above 608 in flight, so the store keeps at most 256 open.
      max_conns_per_host = 256
    })
  })
}

# alertmanager-1 (replica A) on ds-1.
# Phase 1 stub config; Phase 5 wires the real SMTP routing tree.
resource "portainer_stack" "alertmanager_1" {
  name            = "alertmanager"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  # alertmanager_config is defined later in this file (alongside the
  # prometheus_2 stub) and reused here so both replicas serve identical
  # configs. The local is referenced before its declaration in source order
  # but Terraform resolves locals graph-wide.
  stack_file_content = templatefile("${path.module}/stacks/alertmanager.yml.tftpl", {
    alertmanager_config = local.alertmanager_config
  })
}

# karma — Alertmanager dashboard UI (prymitive/karma) on dockermaster.
# Reads from alertmanager-1 over docker-servers-net. Listed-as-a-cluster
# config so we can add alertmanager-2 to `servers:` in the stack file
# when Phase 2 of the alerting plane lands (no terraform churn).
resource "portainer_stack" "karma" {
  name            = "karma"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/karma.yml")
}

# node-exporter on ds-1 (host network mode, no IP allocation needed).
# Phase 3 will add identical stacks for ds-2 and dockermaster.
resource "portainer_stack" "node_exporter_ds1" {
  name            = "node-exporter-ds1"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/node-exporter-ds1.yml")
}

# cadvisor on ds-1 (host network mode, privileged). Phase 3 expands.
resource "portainer_stack" "cadvisor_ds1" {
  name            = "cadvisor-ds1"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/cadvisor-ds1.yml")
}

# ──────────────────────────────────────────────
# Phase 3b — node-exporter + cadvisor expansion (task #26)
#
# Deploy the same exporter pair on the three remaining hosts so every
# Docker host (and the NAS) reports node + container metrics. Both
# replicas of prometheus discover these via the static `node_exporters`
# and `cadvisors` jobs — no per-host scrape config needed beyond a
# target list.
#
# All exporters use network_mode: host, so no IP allocation from the
# macvlan pool is required. NAS variants diverge from the Linux template
# for DSM-specific paths (no /dev/disk, no systemd, docker root at
# /volume2/@docker) — see the per-file headers for details.
# ──────────────────────────────────────────────

# node-exporter on dockermaster (host network mode).
resource "portainer_stack" "node_exporter_dm" {
  name            = "node-exporter-dm"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/node-exporter-dm.yml")
}

# thanos-compactor on ds-2 (Phase 1 batch plane).
# Single instance — TWO compactors against the same bucket WILL corrupt
# blocks per upstream docs. Owns block compaction, downsampling
# (raw->5m->1h), retention enforcement, and replica-label dedup.
# Reads/writes via objstore-ds2 → minio-2 (loopback-fast on ds-2).
resource "portainer_stack" "thanos_compact" {
  name            = "thanos-compact"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/thanos-compact.yml.tftpl", {
    objstore_config = templatefile("${path.module}/stacks/objstore-ds2.yml.tftpl", {
      access_key = data.vault_kv_secret_v2.thanos.data["access_key"]
      secret_key = data.vault_kv_secret_v2.thanos.data["secret_key"]
    })
  })
}

# thanos-ruler on ds-2 (Phase 1 batch plane).
# Single instance per design — long-window alerts that require
# >15d history (capacity trends, cert-expiry beyond 30d, SLO burn-rate)
# evaluate over Thanos data via the Querier. Short-window alerts stay
# native to both prometheus replicas (no SPOF).
# Initial deploy ships with an empty rules placeholder; real rules in a
# follow-up PR.
resource "portainer_stack" "thanos_rule" {
  name            = "thanos-rule"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/thanos-rule.yml.tftpl", {
    objstore_config = templatefile("${path.module}/stacks/objstore-ds2.yml.tftpl", {
      access_key = data.vault_kv_secret_v2.thanos.data["access_key"]
      secret_key = data.vault_kv_secret_v2.thanos.data["secret_key"]
    })
    thanos_rules_yml = file("${path.module}/stacks/thanos-rules.yml")
  })
}

# postgres_exporter for keycloak-db-0 (repmgr node on dockermaster, homelab/postgres-repmgr).
# DATA_SOURCE_NAME uses the postgres superuser bootstrap creds from Vault.
resource "portainer_stack" "postgres_exporter_keycloak_db_0" {
  name            = "postgres-exporter-keycloak-db-0"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/postgres-exporter-keycloak-db-0.yml.tftpl", {
    data_source_name = "postgresql://postgres:${data.vault_kv_secret_v2.keycloak.data["postgres_root_password"]}@192.168.59.44:5432/postgres?sslmode=disable"
  })
}

# postgres_exporter for keycloak-db-1 (repmgr node on ds-1, homelab/postgres-repmgr).
resource "portainer_stack" "postgres_exporter_keycloak_db_1" {
  name            = "postgres-exporter-keycloak-db-1"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/postgres-exporter-keycloak-db-1.yml.tftpl", {
    data_source_name = "postgresql://postgres:${data.vault_kv_secret_v2.keycloak.data["postgres_root_password"]}@192.168.59.54:5432/postgres?sslmode=disable"
  })
}

# postgres_exporter for postgres-rundeck (vanilla postgres:17 on ds-1).
# Standalone postgres so no replication-state metrics; main interest is
# connection-pool saturation + query metrics.
resource "portainer_stack" "postgres_exporter_rundeck" {
  name            = "postgres-exporter-rundeck"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/postgres-exporter-rundeck.yml.tftpl", {
    data_source_name = "postgresql://rundeck:${data.vault_kv_secret_v2.rundeck.data["db_password"]}@192.168.59.23:5432/rundeck?sslmode=disable"
  })
}

# nginx-prometheus-exporter on dockermaster — sidecar to nginx-rproxy.
# Scrapes the local stub_status server (gated to Docker bridge ranges,
# not in `expose:`) over the shared `rproxy` bridge network.
resource "portainer_stack" "nginx_exporter" {
  name            = "nginx-exporter"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/nginx-exporter.yml")
}

# node-exporter on ds-2 (host network mode).
resource "portainer_stack" "node_exporter_ds2" {
  name            = "node-exporter-ds2"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/node-exporter-ds2.yml")
}

# node-exporter on the Synology NAS (DSM, host network mode).
resource "portainer_stack" "node_exporter_nas" {
  name            = "node-exporter-nas"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/node-exporter-nas.yml")
}

# cadvisor on dockermaster (host network mode, privileged).
resource "portainer_stack" "cadvisor_dm" {
  name            = "cadvisor-dm"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/cadvisor-dm.yml")
}

# cadvisor on ds-2 (host network mode, privileged).
resource "portainer_stack" "cadvisor_ds2" {
  name            = "cadvisor-ds2"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/cadvisor-ds2.yml")
}

# cadvisor on the Synology NAS (DSM, host network mode, privileged).
# Docker root mounted from /volume2/@docker (DSM-specific path).
resource "portainer_stack" "cadvisor_nas" {
  name            = "cadvisor-nas"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/cadvisor-nas.yml")
}

# snmp-exporter on ds-1. Bind-mounts the legacy ~17k-line snmp.yml from
# /nfs/dockermaster/docker/snmp-exporter/snmp.yml — the orchestrator must
# pre-stage this file before the legacy prometheus stack is destroyed in
# Phase 0 (or accept a brief snmp scrape gap).
#
# switch24a (2026-11-16): the generated switch module is read from
# dockermaster/docker/snmp-exporter/snmp-switch24a.yml (regen.sh output)
# and injected through `configs:`. The community stays a Compose variable
# in that file; the env block below fills it from Vault at deploy time.
resource "portainer_stack" "snmp_exporter" {
  name            = "snmp-exporter"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/snmp-exporter.yml.tftpl", {
    switch24a_config = file("${path.module}/../../dockermaster/docker/snmp-exporter/snmp-switch24a.yml")
  })

  env {
    name  = "SWITCH24A_SNMP_COMMUNITY"
    value = data.vault_kv_secret_v2.switch24a.data["snmp_community"]
  }
}

# pve-exporter on dockermaster (Phase 3c — Proxmox VE metrics).
# Token credentials read from Vault; pve.yml rendered inline (single-host
# config, no point in a separate template file). The Prometheus scrape job
# `pve` lives in locals.tf and points at this exporter; relabel rewrites
# __address__ from the PVE node target back to pve-exporter:9221.
locals {
  pve_exporter_config = <<-EOT
    default:
      user: prometheus@pam
      token_name: metrics
      token_value: ${data.vault_kv_secret_v2.proxmox_api_token.data["token_secret"]}
      verify_ssl: false
  EOT
}

resource "portainer_stack" "pve_exporter" {
  name            = "pve-exporter"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/pve-exporter.yml.tftpl", {
    pve_config = local.pve_exporter_config
  })
}

# ──────────────────────────────────────────────
# Watchtower → dockerserver-1
# Auto-updates opted-in containers daily at 4:30 AM (dockermaster at 4 AM)
# ──────────────────────────────────────────────
resource "portainer_stack" "watchtower" {
  name            = "watchtower"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/watchtower.yml")

  env {
    name  = "WATCHTOWER_API_TOKEN"
    value = data.vault_kv_secret_v2.watchtower.data["api_token"]
  }

  # Phase 3a: macvlan IP for Prometheus scrape of /v1/metrics on :8080
  env {
    name  = "WATCHTOWER_MACVLAN_IP"
    value = "192.168.59.36"
  }

  # Daily update run. dockermaster runs at 04:00 and ds-1 at 04:30, so the two
  # cloudflared tunnel replicas never restart at the same time.
  env {
    name  = "WATCHTOWER_SCHEDULE"
    value = "0 30 4 * * *"
  }
}

# ──────────────────────────────────────────────
# Watchtower — dockermaster (control plane)
# Separate instance; removed in Phase 4 when dockermaster is slimmed
# ──────────────────────────────────────────────
resource "portainer_stack" "watchtower_dm" {
  name            = "watchtower"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  # Own file: no macvlan IP, API published on 192.168.48.44:18080 instead.
  # See the header of stacks/watchtower-dm.yml.
  stack_file_content = file("${path.module}/stacks/watchtower-dm.yml")

  env {
    name  = "WATCHTOWER_API_TOKEN"
    value = data.vault_kv_secret_v2.watchtower.data["api_token"]
  }

  # Daily update run. dockermaster runs at 04:00 and ds-1 at 04:30, so the two
  # cloudflared tunnel replicas never restart at the same time.
  env {
    name  = "WATCHTOWER_SCHEDULE"
    value = "0 0 4 * * *"
  }
}

# ──────────────────────────────────────────────
# MinIO S3 Storage → dockerserver-1
# Object storage — root credentials from Vault
# Image: PGSTY Silo (MinIO fork). Both sites must run the same build.
# ──────────────────────────────────────────────
resource "portainer_stack" "minio" {
  name            = "minio"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/minio.yml")

  env {
    name  = "MINIO_ROOT_USER"
    value = data.vault_kv_secret_v2.minio.data["root_user"]
  }

  env {
    name  = "MINIO_ROOT_PASSWORD"
    value = data.vault_kv_secret_v2.minio.data["root_password"]
  }

  env {
    name  = "MINIO_OIDC_CLIENT_SECRET"
    value = data.vault_kv_secret_v2.keycloak_clients.data["minio_client_secret"]
  }
}

# ──────────────────────────────────────────────
# MinIO S3 Replica → dockerserver-2
# Site replication peer for minio on ds-1
# Data on the NAS NFS share (MinIO/minio-2-data) since 2026-05-27
# ──────────────────────────────────────────────
resource "portainer_stack" "minio_2" {
  name            = "minio-2"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/minio-2.yml")

  env {
    name  = "MINIO_ROOT_USER"
    value = data.vault_kv_secret_v2.minio.data["root_user"]
  }

  env {
    name  = "MINIO_ROOT_PASSWORD"
    value = data.vault_kv_secret_v2.minio.data["root_password"]
  }

  env {
    name  = "MINIO_OIDC_CLIENT_SECRET"
    value = data.vault_kv_secret_v2.keycloak_clients.data["minio_client_secret"]
  }
}

# ──────────────────────────────────────────────
# FreeSWITCH VoIP/SIP Server → dockerserver-2
# SIP credentials from Vault
# ──────────────────────────────────────────────
# FreeSWITCH: the XML files that hold secrets, and modules.conf.xml (mod_xml_rpc off), live in
# stacks/freeswitch/ and get their secrets from Vault secret/homelab/freeswitch. The stack mounts them
# over the NFS config. Rebuilt after the 2026-11-27 compromise.
locals {
  freeswitch_files = {
    for f in fileset("${path.module}/stacks/freeswitch", "**/*.xml") :
    f => templatefile("${path.module}/stacks/freeswitch/${f}", { s = data.vault_kv_secret_v2.freeswitch.data })
  }
}

resource "portainer_stack" "freeswitch" {
  name            = "freeswitch"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/freeswitch.yml.tftpl", {
    fs_files = local.freeswitch_files
  })

  env {
    name  = "ESL_PASSWORD"
    value = data.vault_kv_secret_v2.freeswitch.data["esl_password"]
  }
}

# ──────────────────────────────────────────────
# Keycloak DB HA cluster — PostgreSQL with repmgr
# Node 0 on dockermaster, node 1 on dockerserver-1. Either can be primary (check live).
# Auto-failover via repmgrd; JDBC clients use a multi-host URL.
# Image: homelab/postgres-repmgr, source dockermaster/docker/postgres-repmgr/ (README there).
# The image is pushed to zot before an apply; `compose up` pulls it when it is missing.
# ──────────────────────────────────────────────
resource "portainer_stack" "keycloak_db_0" {
  name            = "keycloak-db-0"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"
  pull_image      = false # pulled from zot by `compose up` when missing; the tag is never reused

  stack_file_content = file("${path.module}/stacks/keycloak-db-0.yml")

  env {
    name  = "POSTGRES_ROOT_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["postgres_root_password"]
  }
  env {
    name  = "DB_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["db_password"]
  }
  env {
    name  = "REPMGR_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["repmgr_password"]
  }
}

resource "portainer_stack" "keycloak_db_1" {
  name            = "keycloak-db-1"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/keycloak-db-1.yml")

  env {
    name  = "POSTGRES_ROOT_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["postgres_root_password"]
  }
  env {
    name  = "DB_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["db_password"]
  }
  env {
    name  = "REPMGR_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["repmgr_password"]
  }
}

# ──────────────────────────────────────────────
# Keycloak Identity Provider
# SSO + user management — credentials from Vault
# ──────────────────────────────────────────────
resource "portainer_stack" "keycloak" {
  name            = "keycloak"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/keycloak.yml")

  env {
    name  = "KC_HOSTNAME"
    value = "auth.cf.lcamaral.com"
  }

  env {
    name  = "KC_DB_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["db_password"]
  }

  env {
    name  = "KEYCLOAK_ADMIN_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["admin_password"]
  }
}

# ──────────────────────────────────────────────
# Keycloak 2 (on dockerserver-1) — Infinispan cluster peer
# ──────────────────────────────────────────────
resource "portainer_stack" "keycloak_2" {
  name            = "keycloak-2"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/keycloak-2.yml")

  env {
    name  = "KC_HOSTNAME"
    value = "auth.cf.lcamaral.com"
  }

  env {
    name  = "KC_DB_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["db_password"]
  }

  env {
    name  = "KEYCLOAK_ADMIN_PASSWORD"
    value = data.vault_kv_secret_v2.keycloak.data["admin_password"]
  }
}

# ──────────────────────────────────────────────
# Postfix SMTP Relay
# Outbound mail via DreamHost SMTP — credentials from Vault
# ──────────────────────────────────────────────
resource "portainer_stack" "postfix_relay" {
  name            = "postfix-relay"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/postfix-relay.yml")

  env {
    name  = "SMTP_USERNAME"
    value = data.vault_kv_secret_v2.smtp.data["username"]
  }

  env {
    name  = "SMTP_PASSWORD"
    value = data.vault_kv_secret_v2.smtp.data["password"]
  }
}

# ──────────────────────────────────────────────
# Homelab Portal (login.cf.lcamaral.com)
# Custom SSO login UI backed by Keycloak
# Secrets from Vault: keycloak/clients + portal
# ──────────────────────────────────────────────
resource "portainer_stack" "homelab_portal" {
  name            = "homelab-portal"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/homelab-portal.yml")

  env {
    name  = "KEYCLOAK_CLIENT_SECRET"
    value = data.vault_kv_secret_v2.keycloak_clients.data["homelab_portal_secret"]
  }

  env {
    name  = "SESSION_SECRET"
    value = data.vault_kv_secret_v2.portal.data["session_secret"]
  }

  env {
    name  = "SESSION_ENCRYPTION_KEY"
    value = data.vault_kv_secret_v2.portal.data["session_encryption_key"]
  }
}

# ──────────────────────────────────────────────
# Homelab Portal replica 2 on dockerserver-1 — stateless, no sticky needed
# ──────────────────────────────────────────────
resource "portainer_stack" "homelab_portal_2" {
  name            = "homelab-portal-2"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/homelab-portal-2.yml")

  env {
    name  = "KEYCLOAK_CLIENT_SECRET"
    value = data.vault_kv_secret_v2.keycloak_clients.data["homelab_portal_secret"]
  }

  env {
    name  = "SESSION_SECRET"
    value = data.vault_kv_secret_v2.portal.data["session_secret"]
  }

  env {
    name  = "SESSION_ENCRYPTION_KEY"
    value = data.vault_kv_secret_v2.portal.data["session_encryption_key"]
  }
}

# ──────────────────────────────────────────────
# Pi-hole HA — Pattern B execution (task #26)
#
# Three pihole instances across two physical hosts:
#   pihole-1 (existing) — Proxmox LXC 10000, 192.168.100.254
#   pihole-2 (this)     — Docker on dockerserver-1, macvlan 192.168.59.50
#   pihole-3 (this)     — Docker on NAS, macvlan 192.168.4.236
#
# Authoritative records for d.lcamaral.com live in the repo at
# pihole/dnsmasq.d/04-d-lcamaral-com.conf (single source of truth).
# The compose templates use docker `configs:` with inline `content:` to
# inject the file at the target path inside each container — terraform
# `templatefile()` interpolates the content at apply time. When the source
# file changes, the rendered stack content changes, terraform sees the
# diff, and Portainer re-deploys the stack. No host filesystem coupling.
# ──────────────────────────────────────────────

locals {
  pihole_dnsmasq_zone   = file("${path.module}/../../pihole/dnsmasq.d/04-d-lcamaral-com.conf")
  pihole_home_zone      = file("${path.module}/../../pihole/dnsmasq.d/05-home.conf")
  pihole_host_overrides = file("${path.module}/../../pihole/dnsmasq.d/06-host-overrides.conf")
}

resource "portainer_stack" "pihole_2" {
  name            = "pihole-2"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/pihole-2.yml.tftpl", {
    dnsmasq_content        = local.pihole_dnsmasq_zone
    home_content           = local.pihole_home_zone
    host_overrides_content = local.pihole_host_overrides
  })

  env {
    name  = "WEBPASSWORD"
    value = data.vault_kv_secret_v2.pihole.data["admin_password"]
  }
}

resource "portainer_stack" "pihole_3" {
  name            = "pihole-3"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/pihole-3.yml.tftpl", {
    dnsmasq_content        = local.pihole_dnsmasq_zone
    home_content           = local.pihole_home_zone
    host_overrides_content = local.pihole_host_overrides
  })

  env {
    name  = "WEBPASSWORD"
    value = data.vault_kv_secret_v2.pihole.data["admin_password"]
  }
}

# ──────────────────────────────────────────────
# Phase 3e — pihole-exporter × 3 (eko/pihole-exporter v1.2.0)
#
# One exporter per pihole instance, each running on the same physical
# host as its target pihole. The PIHOLE_PASSWORD comes from Vault
# (`secret/homelab/pihole`, key `admin_password`) — single shared
# password across all three. Three separate stacks (rather than one
# multi-target exporter) give each a clean lifecycle and a distinct
# `instance:` label in Prometheus.
#
# Static IPs:
#   pihole-exporter-1 (dm)   → 192.168.59.41 → scrapes pihole-1 (192.168.100.254)
#   pihole-exporter-2 (ds-1) → 192.168.59.42 → scrapes pihole-2 (192.168.59.50)
#   pihole-exporter-3 (NAS)  → 192.168.4.240 → scrapes pihole-3 (192.168.4.236)
#
# The Prometheus scrape job lives in locals.tf under `pihole`. Both
# replicas pull it.
# ──────────────────────────────────────────────

resource "portainer_stack" "pihole_exporter_1" {
  name            = "pihole-exporter-1"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/pihole-exporter-1.yml")

  # Pi-hole v6 App Password (per-instance) — see Vault key
  # `secret/homelab/pihole.pihole_1_app_password`. Generated via
  # the Pi-hole web UI Settings → API → Configure App Password.
  env {
    name  = "PIHOLE_API_KEY"
    value = data.vault_kv_secret_v2.pihole.data["pihole_1_app_password"]
  }
}

resource "portainer_stack" "pihole_exporter_2" {
  name            = "pihole-exporter-2"
  endpoint_id     = var.ds1_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/pihole-exporter-2.yml")

  env {
    name  = "PIHOLE_API_KEY"
    value = data.vault_kv_secret_v2.pihole.data["pihole_2_app_password"]
  }
}

# ──────────────────────────────────────────────
# Phase 4: Grafana on dockermaster
#
# Federated read of Thanos Query (192.168.59.26:10902) — single
# datasource serving both prometheus replicas + thanos-store-gw history.
# OIDC SSO via the `grafana` client in the Keycloak `homelab` realm.
# Static break-glass admin password from Vault.
# ──────────────────────────────────────────────
resource "portainer_stack" "grafana" {
  name            = "grafana"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  # Dashboard JSONs in stacks/grafana-dashboards/*.json get auto-rendered
  # into Compose `configs:` blocks per file — no bind-mount, no manual scp.
  # Add a dashboard: drop a JSON file in that dir, re-run `terraform apply`.
  #
  # Subfolder convention: stacks/grafana-dashboards/ → Grafana folder
  # "Homelab" (catch-all). stacks/grafana-dashboards-observability/ →
  # folder "Observability" (Thanos/Prometheus/Alertmanager stack health).
  # New subfolder = new dir + new map here + new provider in the .tftpl.
  stack_file_content = templatefile("${path.module}/stacks/grafana.yml.tftpl", {
    dashboards = {
      for f in fileset("${path.module}/stacks/grafana-dashboards", "*.json") :
      trimsuffix(f, ".json") => file("${path.module}/stacks/grafana-dashboards/${f}")
    }
    dashboards_observability = {
      for f in fileset("${path.module}/stacks/grafana-dashboards-observability", "*.json") :
      trimsuffix(f, ".json") => file("${path.module}/stacks/grafana-dashboards-observability/${f}")
    }
  })

  env {
    name  = "GRAFANA_ADMIN_PASSWORD"
    value = data.vault_kv_secret_v2.grafana_admin.data["password"]
  }
  env {
    name  = "GRAFANA_OIDC_CLIENT_ID"
    value = data.vault_kv_secret_v2.grafana_oidc.data["client_id"]
  }
  env {
    name  = "GRAFANA_OIDC_CLIENT_SECRET"
    value = data.vault_kv_secret_v2.grafana_oidc.data["client_secret"]
  }
}

resource "portainer_stack" "pihole_exporter_3" {
  name            = "pihole-exporter-3"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = file("${path.module}/stacks/pihole-exporter-3.yml")

  env {
    name  = "PIHOLE_API_KEY"
    value = data.vault_kv_secret_v2.pihole.data["pihole_3_app_password"]
  }
}

# ──────────────────────────────────────────────
# orbital-sync — DEFERRED
#
# Pi-hole v6 is not yet supported by orbital-sync (latest 1.8.4 still
# targets the v5 PHP admin endpoints; v6 introduced a new REST API at
# /api/auth which 1.x cannot speak). orbital-sync v2.x with v6 support
# is in progress upstream but unreleased as of 2026-04-14.
#
# Until then, gravity DB + adlist sync between pihole-1/2/3 must be done
# manually (Pi-hole v6 has Teleporter export/import in the web UI). The
# /etc/dnsmasq.d/04-d-lcamaral-com.conf records on all 3 instances are
# kept in sync automatically via the compose `configs:` block above —
# only the gravity/adlist side is impacted by this gap.
#
# When orbital-sync 2.x ships, restore this resource pointing at
# stacks/orbital-sync.yml with image bumped to the v6 tag.
# ──────────────────────────────────────────────

# ──────────────────────────────────────────────
# Prometheus + Thanos HA (Phase 2 — replica B on NAS)
#
# `prometheus-2` + `thanos-sidecar-2` + `alertmanager-2` deployed as a
# single Portainer stack on the Synology NAS endpoint, on the home-net
# macvlan. Replica A (`prometheus-1` + `thanos-sidecar-1` + `alertmanager-1`)
# lives on ds-1; the pair survives a Proxmox outage.
#
# IPs are allocated from the home-net 192.168.4.232/29 pool — see the
# header comment in stacks/prometheus-2.yml.tftpl for the .237/.238/.239
# assignment.
#
# Three template variables are interpolated by templatefile():
#   prometheus_config   — full prometheus.yml body (scrape jobs +
#                         external_labels + alerting + rule_files).
#                         Identical to prometheus-1 except for the
#                         `replica: B` external label.
#   alertmanager_config — full alertmanager.yml body. Same SMTP routing
#                         as alertmanager-1 (intentionally duplicated;
#                         the gossip cluster keeps state in sync).
#   objstore_config_nas — Thanos S3 objstore config rendered from
#                         stacks/objstore-nas.yml.tftpl. The NAS sidecar
#                         reaches MinIO via https://s3.d.lcamaral.com:443
#                         (TLS, via nginx-rproxy) — the ds-1 sidecar uses
#                         the internal http://192.168.59.17:9000.
#
# `prometheus_scrape_config` and `alertmanager_config` locals live in
# locals.tf — that's the single source of truth for both replicas. Edit
# there to update the scrape jobs or alert routing; the resource block
# below picks up changes on next `terraform apply`.
# ──────────────────────────────────────────────

# Phase 2 prometheus-2 references:
#   local.prometheus_scrape_config — shared with prometheus-1 (locals.tf)
#   local.alertmanager_config      — shared with alertmanager-1 (locals.tf)
# The replica differentiation (external_labels.replica = B) is injected
# inside the prometheus-2.yml.tftpl compose via a per-stack CLI flag, not
# in the YAML body — this keeps a single source-of-truth scrape config.
resource "portainer_stack" "prometheus_2" {
  name            = "prometheus-2"
  endpoint_id     = portainer_environment.nas.id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/prometheus-2.yml.tftpl", {
    prometheus_config   = local.prometheus_scrape_config_b
    alertmanager_config = local.alertmanager_config
    objstore_config_nas = templatefile("${path.module}/stacks/objstore-nas.yml.tftpl", {
      access_key = data.vault_kv_secret_v2.thanos.data["access_key"]
      secret_key = data.vault_kv_secret_v2.thanos.data["secret_key"]
    })
    # Phase 3d — Home Assistant scrape token (DECISIONS.md Q8).
    ha_token = data.vault_kv_secret_v2.ha_metrics_token.data["token"]
    # Phase 3a — Watchtower HTTP API bearer token (scraped on :8080/v1/metrics).
    watchtower_token = data.vault_kv_secret_v2.watchtower.data["api_token"]
    # Phase 3a — MinIO Prometheus bearer JWT (scraped on /minio/v2/metrics/cluster).
    minio_jwt = data.vault_kv_secret_v2.minio_metrics_jwt.data["token"]
    # Phase 3f — Rundeck API bearer token (scraped on :4440/metrics).
    rundeck_token = data.vault_kv_secret_v2.rundeck.data["api_token"]
    # Phase 3h — blackbox file_sd target lists (rendered as JSON in locals.tf).
    # Phase 3f extends with the tcp list (FreeSWITCH SIP, RustDesk hbbs/hbbr).
    blackbox_http_targets   = local.blackbox_http_targets
    blackbox_icmp_targets   = local.blackbox_icmp_targets
    blackbox_ssl_targets    = local.blackbox_ssl_targets
    blackbox_dns_targets    = local.blackbox_dns_targets
    blackbox_tcp_targets    = local.blackbox_tcp_targets
    blackbox_rproxy_targets = local.blackbox_rproxy_targets
    # Phase 5 (initial slice): TLS cert-expiry alert rules.
    prometheus_rules_yml = local.prometheus_rules_yml
  })
}

# ──────────────────────────────────────────────
# Phase 3h: blackbox-exporter on dockermaster
#
# Provides HTTP/ICMP/TCP/SSL/DNS probes consumed by the `blackbox-*`
# Prometheus jobs (defined in locals.tf for both replicas). Pinned image
# v0.28.0 per generated/prometheus-thanos-monitoring/VERSIONS.md.
#
# Static IP 192.168.59.45 from the docker-servers-net free pool. Lives
# on dockermaster (control-plane) so probes can reach the home-net
# (NAS, pfSense, Pi-holes) and the cf-tunnel origins via the same edge
# Prometheus reaches today.
#
# blackbox.yml is rendered from local.blackbox_config and injected via
# docker `configs:` — same pattern as the rest of the monitoring stacks.
# ──────────────────────────────────────────────
resource "portainer_stack" "blackbox_exporter" {
  name            = "blackbox-exporter"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/blackbox-exporter.yml.tftpl", {
    blackbox_config = local.blackbox_config
  })
}

# ──────────────────────────────────────────────
# OTel Collector on dockermaster (Phase A — OTLP push cache for wifi probes)
#
# Always-up caching layer between the single-radio ESP32 wifi probes and
# Prometheus. The probes PUSH OTLP/HTTP (plain, :4318); the collector's
# prometheus exporter holds each series for 30m and serves it on :8889 for
# both Prometheus replicas to scrape — closing the band-switch dark windows
# that produced gaps when Prometheus scraped the probes directly.
#
# Static IP 192.168.59.46 from the docker-servers-net free pool (next free
# after .45 blackbox). Config rendered from local.otelcol_config and injected
# via docker `configs:` — same pattern as blackbox/pihole. Inert until probe
# firmware (Phase B/C) starts pushing.
# ──────────────────────────────────────────────
resource "portainer_stack" "otel_collector" {
  name            = "otel-collector"
  endpoint_id     = var.endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/otel-collector.yml.tftpl", {
    otelcol_config = local.otelcol_config
  })
}

# Phase 3f: Twingate metrics are now scraped natively from the
# connector containers (TWINGATE_METRICS_PORT=9999) — see twingate-a.yml
# and twingate-b.yml. The earlier twingate-exporter stack (Admin-API
# poller) was removed when we discovered (a) no upstream image exists
# and (b) the connector itself exposes /metrics in v1.80+.

# Ollama embedding service (ds-1, 192.168.59.53) was removed — container had
# been stopped for months and its only planned consumer (Honcho) was never
# deployed. Spec kept for history: docs/superpowers/specs/2026-05-21-ollama-deployment-design.md

# ──────────────────────────────────────────────
# Project NOMAD (ds-2) — offline knowledge/RAG server
# Spec: docs/superpowers/specs/2026-11-13-project-nomad-deployment-design.md
# nomad_admin on docker-servers-net @ 192.168.59.60; ollama (embeddings only,
# nomic-embed-text:v1.5), cli-proxy-api (Google/Antigravity subscription OAuth),
# and litellm (OpenAI-compatible router) stay on the project-nomad_default bridge.
# ──────────────────────────────────────────────
resource "portainer_stack" "nomad" {
  name            = "nomad"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/../../dockermaster/docker/compose/nomad/docker-compose.yml.tftpl", {
    litellm_config = file("${path.module}/../../dockermaster/docker/compose/nomad/litellm-config.yaml")
    cli_proxy_config = templatefile("${path.module}/../../dockermaster/docker/compose/nomad/cli-proxy-config.yaml.tftpl", {
      cli_proxy_api_key = data.vault_kv_secret_v2.nomad.data["cli_proxy_api_key"]
    })
  })

  env {
    name  = "NOMAD_APP_KEY"
    value = data.vault_kv_secret_v2.nomad.data["app_key"]
  }
  env {
    name  = "NOMAD_DB_PASSWORD"
    value = data.vault_kv_secret_v2.nomad.data["db_password"]
  }
  env {
    name  = "NOMAD_MYSQL_ROOT_PASSWORD"
    value = data.vault_kv_secret_v2.nomad.data["mysql_root_password"]
  }
  env {
    name  = "CLI_PROXY_API_KEY"
    value = data.vault_kv_secret_v2.nomad.data["cli_proxy_api_key"]
  }
  env {
    name  = "ANTIGRAVITY_AUTH_JSON"
    value = data.vault_kv_secret_v2.nomad.data["antigravity_auth_json"]
  }
}

# Independent Nomic/BGE-M3 smoke evaluation; never routes production requests.
resource "portainer_stack" "nomad_embedding_eval" {
  name            = "nomad-embedding-eval"
  endpoint_id     = var.ds2_endpoint_id
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/../../dockermaster/docker/compose/nomad/embedding-eval.yml.tftpl", {
    evaluator = file("${path.module}/../../scripts/nomad-embedding-eval.py")
    corpus    = file("${path.module}/../../tests/fixtures/nomad-embedding-eval.json")
  })
}

# ──────────────────────────────────────────────
# fecti-votes → dm, ds-1, ds-2 — public FECTI 2026 vote board
# (fecti.cf.lcamaral.com). One copy per rproxy host on the `rproxy`
# bridge network (alias `fecti-votes`); no docker-servers-net IP.
# app.py is passed in as a Compose config on the stock python image.
# ──────────────────────────────────────────────
locals {
  fecti_votes_app = file("${path.module}/stacks/fecti-votes/app.py")
  fecti_votes_endpoints = {
    "fecti-votes"   = var.endpoint_id
    "fecti-votes-2" = var.ds1_endpoint_id
    "fecti-votes-3" = var.ds2_endpoint_id
  }
}

resource "portainer_stack" "fecti_votes" {
  for_each        = local.fecti_votes_endpoints
  name            = each.key
  endpoint_id     = each.value
  deployment_type = "standalone"
  method          = "string"

  stack_file_content = templatefile("${path.module}/stacks/fecti-votes.yml.tftpl", {
    stack_name = each.key
    app_py     = local.fecti_votes_app
  })
}
