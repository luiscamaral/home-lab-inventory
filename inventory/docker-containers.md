# Docker Container Inventory

> **Last refreshed:** 2026-04-30 after NAS Direct Agent switch + pihole HA completion
> **Source of truth:** `terraform/portainer/stacks.tf` (Portainer-managed) + on-host `docker ps`
> **HA topology:** see `docs/ha-architecture.md`

## NAS Server (Synology)

### System Information

- **Host**: nas (Synology NAS)
- **Docker**: 24.0.2 via Synology Container Manager (API 1.43)
- **Docker Compose**: v2.20.1
- **Docker Root**: `/volume2/@docker`
- **Storage Driver**: btrfs
- **Portainer**: **Direct Agent** endpoint ID 14 (name: "nas") — switched from
  Edge Agent on 2026-04-15 (task #38); see `docs/ha-architecture.md`
- **Agent image**: `portainer/agent:2.39.1`
- **Agent address**: `tcp://192.168.4.235:9001` (home-net macvlan)
- **Agent compose**: `nas:/volume2/docker/portainer-agent/docker-compose.yml`
  (bootstrap-only, not Terraform-managed since Terraform would need the
  agent to be up before managing anything on NAS)

### Running Containers on NAS (4 stacks + 1 agent)

#### Portainer Docker Agent

- **portainer-agent**
  - Image: `portainer/agent:2.39.1`
  - Network: `home-net` macvlan at 192.168.4.235
  - Mode: Direct Agent (inbound TCP from Portainer at 192.168.59.2)
  - Purpose: Lets Portainer manage containers on NAS

#### NAS Portainer Stacks (Endpoint ID 14)

##### Twingate Connector (TF-managed: `portainer_stack.twingate_nas`)

- **twingate-connector**
  - Network: macvlan
  - IP: 192.168.1.4
  - Compose: `nas/docker/twingate-connector/`
  - Terraform: `portainer_stack.twingate_nas` in `terraform/portainer/stacks.tf`
  - Purpose: Twingate zero-trust network connector on NAS

##### Speed Test (TF-managed: `portainer_stack.openspeedtest`)

- **speed-test**
  - Image: openspeedtest/openspeedtest
  - Network: macvlan
  - IP: 192.168.4.234
  - Compose: `nas/docker/speed-test/`
  - Terraform: `portainer_stack.openspeedtest` in `terraform/portainer/stacks.tf`
  - Purpose: OpenSpeedTest local network speed test server

##### NetBoot.xyz (TF-managed: `portainer_stack.netbootxyz`)

- **netbootxyz**
  - Image: lscr.io/linuxserver/netbootxyz (v0.7.6)
  - Network: macvlan
  - IP: 192.168.4.232
  - Compose: `nas/docker/netbootxyz/`
  - Terraform: `portainer_stack.netbootxyz` in `terraform/portainer/stacks.tf`
  - Purpose: Network boot server for PXE booting

##### pihole-3 (Stack ID: 93, Terraform-managed)

- **pihole-3-pihole-1** — `pihole/pihole:2025.10.0`
  - Network: `home-net` macvlan at 192.168.4.236
  - Terraform: `portainer_stack.pihole_3` in `terraform/portainer/stacks.tf`
  - Compose template: `terraform/portainer/stacks/pihole-3.yml.tftpl`
  - dnsmasq.d records injected via Docker Compose `configs: content:` from
    `pihole/dnsmasq.d/{04-d-lcamaral-com,05-home,06-host-overrides}.conf`
  - Env: `FTLCONF_dns_listeningMode=all` (accepts cross-subnet queries),
    `FTLCONF_dns_upstreams=192.168.4.1` (forwards to pfSense Unbound)
  - **HA:** 3 of 3 pihole instances (paired with pihole-1 LXC + pihole-2 on ds-1);
    survives loss of Proxmox host (different physical box)
  - Purpose: Authoritative DNS for `d.lcamaral.com` and `home`, ad-blocking

---

## dockermaster (VM 120)

### System info

- **Host**: dockermaster (Proxmox VM 120)
- **OS**: Ubuntu 24.04 LTS
- **CPU**: 20 cores (Intel Xeon E5-2680 v2)
- **RAM**: 62 GB
- **Storage**: 192 GB SSD
- **Network**:
  - LAN: 192.168.48.44/20 (ens19)
  - Macvlan shim: 192.168.59.1/26 (`docker-servers-net`)
- **Docker**: 28.3.2 (API 1.51)
- **NFS mounts**: `/nfs/calibre`, `/nfs/dockermaster` (from NAS)
- **Role**: Control plane + edge + HA peers

### Running containers

#### Edge tier

- **rproxy** — `nginx:1.29-otel`
  - Networks: `docker-servers-net` (192.168.59.28) + `rproxy` bridge (172.24.0.6)
  - Configs: Nginx configuration delivered via Compose `configs:` directive (no NFS bind-mount)
  - **HA:** 1 of 3 (paired with rproxy-2 on ds-1, rproxy-3 on ds-2); shared vhost.d via NFS
  - Purpose: Nginx reverse proxy + SSL termination for `*.d.lcamaral.com`

- **reverse-proxy-promtail-1** — `grafana/promtail:latest`
  - Network: `rproxy` bridge
  - Purpose: Log shipping for Nginx access/error logs

- **cloudflare-tunnel-cloudflare-1** — `cloudflare/cloudflared:latest`
  - Network: `rproxy` bridge (172.24.0.8)
  - **HA:** replica 1 of 3 for tunnel `bologna`
  - Purpose: Forwards `*.cf.lcamaral.com` from Cloudflare edge to local Nginx

#### Auth tier

- **keycloak** — `keycloak/keycloak:26.3`
  - Networks: `docker-servers-net` (192.168.59.13) + `rproxy` bridge (172.24.0.7)
  - **HA:** Infinispan cluster with keycloak-2 (jdbc-ping discovery via `jgroups_ping` table)
  - Purpose: SSO identity provider (`auth.cf.lcamaral.com`)

- **keycloak-db-0** — `zot.d.lcamaral.com/homelab/postgres-repmgr:17.12-repmgr5.5.1-r1`
  - Was `bitnamilegacy/postgresql-repmgr:17.6.0` until 2026-12-05
  - Network: `docker-servers-net` (192.168.59.44)
  - Volumes: local disk `/var/lib/keycloak-ha/db-0-pg17`. The Bitnami data stays in
    `/var/lib/keycloak-ha/db-0` until the user approves its removal.
  - **HA:** repmgr primary or standby (check live); paired with keycloak-db-1 on ds-1
  - Purpose: PostgreSQL backing store for Keycloak cluster
  - Image source and runbook: `dockermaster/docker/postgres-repmgr/README.md`

- **homelab-portal** — `zot.d.lcamaral.com/homelab/homelab-portal:latest` (from zot since 2026-11-06)
  - Networks: `docker-servers-net` (192.168.59.18) + `rproxy` bridge (172.24.0.9)
  - **HA:** stateless replica 1 of 2 (cookie-based session state, shared secrets)
  - Purpose: Custom SSO login UI (`login.cf.lcamaral.com`) backed by Keycloak

#### Backing services

- **vault** — `hashicorp/vault:1.21`
  - Networks: `docker-servers-net` (192.168.59.25) + `rproxy` bridge (172.24.0.5)
  - **HA:** Raft node 1 of 3 (voter)
  - Purpose: Secret management (`vault.d.lcamaral.com`, `vault.cf.lcamaral.com`)

- **zot** — `ghcr.io/project-zot/zot:v2.1.22` (+ one-shot `zot-auth-init`, `busybox:1.37.0`, and the nightly
  `zot-meta-backup` sidecar, `python:3.13.18-alpine3.24`, sharing zot's network namespace: `meta.db` copies on
  `/nfs/dockermaster/docker/zot/backup`, metrics on `192.168.59.5:9199`)
  - Networks: `docker-servers-net` (192.168.59.5) + `rproxy` bridge
  - Volumes: images on the NAS `/nfs/dockermaster/docker/zot/stores/<prefix>` (`homelab`, the Docker Hub, GHCR, Quay,
    registry.k8s.io and GCR caches), `zot-meta` (local disk: `meta.db` and sessions),
    `zot-auth` (regenerated htpasswd, OIDC credentials, session keys)
  - Purpose: OCI registry for `homelab/*` images + on-demand pull-through cache for
    `docker.io`, `ghcr.io`, `quay.io`, `registry.k8s.io`, `gcr.io` (`zot.d.lcamaral.com`, LAN only).
    Single instance. Keycloak SSO (client `zot`, admin group `zot-admins`). See `docs/zot-registry.md`
  - Also served as a pull-only Docker Hub mirror at `hub.d.lcamaral.com` (rproxy vhost rewrite
    `/v2/<repo>` → `/v2/docker.io/<repo>`, LAN only) for dockerd `registry-mirrors`

- **registry** — `registry:2` — **LEGACY, cool-off** (superseded by zot 2026-11-06)
  - Networks: `docker-servers-net` (192.168.59.16) + `rproxy` bridge (172.24.0.3)
  - Purpose: Old private registry (`registry.cf.lcamaral.com`). Kept read-compatible during
    cool-off; nothing pushes to it. Decommission criteria in `docs/zot-registry.md`

- **postfix-relay** — `boky/postfix@sha256:aafc7723…` (postfix 3.10.5, pinned by digest)
  - Networks: `rproxy` bridge (name `postfix-relay`, dm only) and `docker-servers-net` (192.168.59.14,
    `postfix-relay.d.lcamaral.com`, reachable from ds-1/ds-2)
  - Purpose: Outbound SMTP relay via DreamHost, single instance. Smarthost for Keycloak (realm SMTP) and Alertmanager

- **portainer** — `portainer/portainer-ce:latest`
  - Network: `docker-servers-net` (192.168.59.2)
  - Volumes: `/var/run/docker.sock`, `portainer_data`
  - Purpose: Docker management UI (bootstrap, not self-managed via Terraform)

#### Ancillary

- **watchtower** — `containrrr/watchtower:latest`
  - Network: internal bridge
  - Purpose: Auto-update opted-in images at 04:00 daily

#### Monitoring

- **cadvisor-dm-cadvisor-1** — `gcr.io/cadvisor/cadvisor:v0.55.1`
  - Terraform: `portainer_stack.cadvisor_dm`
  - Purpose: Container metrics for dockermaster

- **Grafana** (`grafana-grafana-1`) — `grafana/grafana-oss:13.0.1`
  - Network: `docker-servers-net` (192.168.59.39)
  - Terraform: `portainer_stack.grafana`
  - URLs: `https://grafana.cf.lcamaral.com` (public, Cloudflare tunnel; Grafana `root_url`),
    `https://grafana.d.lcamaral.com` (LAN)
  - Data: SQLite in volume `grafana_grafana_data`, an NFS bind to
    `/nfs/dockermaster/docker/grafana/data` (created 2026-04-29). It is sensitive to NAS
    latency: slow NFS writes cause `SQLITE_BUSY`, 500s and slow logins.
  - Purpose: Monitoring dashboards

- **pihole-exporter-1-pihole-exporter-1** — `ekofr/pihole-exporter:v1.2.0`
  - Terraform: `portainer_stack.pihole_exporter_1`
  - Purpose: Pi-hole metrics exporter

- **pve-exporter-pve-exporter-1** — `prompve/prometheus-pve-exporter:3.8.2`
  - Terraform: `portainer_stack.pve_exporter`
  - Purpose: Proxmox VE metrics exporter

- **thanos-query-thanos-query-1** — `quay.io/thanos/thanos:v0.41.0`
  - Terraform: `portainer_stack.thanos_query`
  - Purpose: Thanos query frontend (federated Prometheus queries)

---

## dockerserver-1 (VM 123)

### System info

- **Host**: dockerserver-1 (Proxmox VM 123)
- **OS**: Ubuntu 24.04.4 LTS (kernel 6.8.0-107-generic)
- **CPU**: 10 cores
- **RAM**: 23 GB
- **Storage**: 113 GB (`/dev/sda2`, 37% used)
- **Network**:
  - LAN: 192.168.48.45/20 (ens19)
  - Macvlan shim: 192.168.59.33/32 (`server-net-shim`)
- **Role**: Primary workloads + HA peers

### Running containers

#### Edge tier

- **rproxy-2** — `nginx:1.29-otel`
  - Networks: `docker-servers-net` (192.168.59.48) + local `rproxy` bridge (172.20.0.3)
  - Volumes: shared Nginx vhost.d via NFS
  - **HA:** 2 of 3
  - Purpose: Nginx reverse proxy replica

- **cloudflare-tunnel-2** — `cloudflare/cloudflared:latest`
  - Network: local `rproxy` bridge (172.20.0.2)
  - **HA:** replica 2 of 3 for tunnel `bologna`
  - Purpose: Tunnel to local Nginx on this host

#### Auth tier

- **keycloak-2** — `keycloak/keycloak:26.3`
  - Network: `docker-servers-net` (192.168.59.43)
  - **HA:** Infinispan peer with keycloak on dm
  - Purpose: Keycloak cluster peer

- **keycloak-db-1** — `zot.d.lcamaral.com/homelab/postgres-repmgr:17.12-repmgr5.5.1-r1`
  - Was `bitnamilegacy/postgresql-repmgr:17.6.0` until 2026-12-05
  - Network: `docker-servers-net` (192.168.59.54)
  - Volumes: local disk `/var/lib/keycloak-ha/db-1-pg17`. The Bitnami data stays in
    `/var/lib/keycloak-ha/db-1` until the user approves its removal.
  - **HA:** repmgr primary or standby (check live)
  - Image source and runbook: `dockermaster/docker/postgres-repmgr/README.md`
  - Purpose: PostgreSQL HA peer for Keycloak

- **homelab-portal-2** — `zot.d.lcamaral.com/homelab/homelab-portal:latest` (from zot since 2026-11-06)
  - Network: `docker-servers-net` (192.168.59.38)
  - **HA:** stateless replica 2 of 2
  - Purpose: Homelab portal replica

#### Backing services

- **vault-2** — `hashicorp/vault:1.21`
  - Network: `docker-servers-net` (192.168.59.9)
  - **HA:** Raft node 2 of 3 (voter)
  - Purpose: Vault cluster peer

- **minio-minio-1** — `docker.io/pgsty/silo:RELEASE.2026-11-12T00-00-00Z`
  - Image: PGSTY Silo (MinIO fork), pinned by digest since 2026-12-05
  - Network: `docker-servers-net` (192.168.59.17)
  - Volumes: `/nfs/dockermaster/docker/MinIO/minio-data` (NFS)
  - **HA:** site replication peer 1 (paired with minio-2 on ds-2)
  - Purpose: S3-compatible object storage (`s3.cf.lcamaral.com`, `minio.cf.lcamaral.com`)

- **twingate-sepia-hornet** — `twingate/connector:1`
  - Network: `docker-servers-net` (192.168.59.12)
  - **HA:** 1 of 2 Twingate connectors (paired with golden-mussel on ds-2)
  - Purpose: Zero-trust remote access connector

#### Workloads (single instance)

- **calibre** — `linuxserver/calibre:v9.20.0-ls437` (pinned; Watchtower disabled)
  - Network: `docker-servers-net` (192.168.59.7)
  - Access: **HTTPS only** (Selkies) — `https://calibre.d.lcamaral.com` or
    `https://192.168.59.7:8181`. Plain `http://…:8080` fails with "requires a secure connection".
  - Volumes: `/nfs/calibre/Library`, `/nfs/calibre/config`, `/nfs/calibre/upload`, `/nfs/calibre/plugins`
  - Purpose: E-book library management (single — SQLite store)
  - SLCO library loans: Get books has "Libby - Salt Lake County Library".
    Source: `dockerserver-1/calibre/plugins/libby-slco-store/`. ACSM Input and DeDRM turn loans into DRM-free EPUB.
    Auto-add folder: `/upload/libby-inbox`.

- **calibre-web** — `lscr.io/linuxserver/calibre-web:latest`
  - Network: `docker-servers-net` (192.168.59.6)
  - Volumes: `/opt/calibre-web/config` (**local ext4 disk**), `/nfs/calibre/calibre-web/Library`
  - Purpose: Web-based e-book reader UI
  - ⚠️ `/config` (SQLite `app.db`) moved off NFS → local disk on 2026-09-06.
    The NFS export is mounted `soft,local_lock=none`, which cannot host SQLite:
    it caused `disk I/O error` / `OSError: [Errno 5]` bursts on 2026-08-24.
    Do **not** move `/config` back to `/nfs/calibre/...`.
    Old NFS dir `/nfs/calibre/calibre-web/config` is now orphaned (kept as rollback).

- `github-runner-homelab` — `myoung34/github-runner:latest`
  - Network: `docker-servers-net` (192.168.59.4)
  - Volumes: `/var/run/docker.sock`, `/nfs/dockermaster/Docker` (read-only)
  - Purpose: Self-hosted GitHub Actions runner for CI/CD

- `github-runner-craftaudible` — `homelab/github-runner-craftaudible:2.338.2-rust1.100.0-mbx1.31.0`
  - Image: built on ds-1 from `dockerserver-1/docker/github-runner-craftaudible/Containerfile`
    (on `myoung34/github-runner:2.338.2-ubuntu-noble`) by `build-craftaudible-runner-image.yml`
  - Network: `docker-servers-net` (192.168.59.53)
  - Volumes: `/var/run/docker.sock`, `/nfs/dockermaster/docker/github-runner-craftaudible/work` (same path inside)
  - Purpose: Stateful runner for the Linux CI jobs of `tbiot2/CraftAudible`
    (labels `self-hosted,linux,x64,lab,craftaudible`). Token: Vault `secret/homelab/github-runner-craftaudible`.
    mbx build cache: local in the container (capped at 10 GiB), remote in MinIO bucket `mbx-craftaudible`.

- **rundeck** — `zot.d.lcamaral.com/homelab/la-rundeck:latest` (switched from registry.cf on 2026-11-08)
  - Network: `docker-servers-net` (192.168.59.22)
  - Volumes: `/nfs/dockermaster/docker/rundeck/data`, `/var/run/docker.sock`
  - Purpose: Job scheduler / runbook automation

- **postgres-rundeck** — `postgres:17.9@sha256:7ad98329…` (PG 17.9-1.pgdg13+1, digest-pinned 2026-11-08)
  - Network: `docker-servers-net` (192.168.59.23)
  - Volumes: `/opt/rundeck/dbdata` (**local ds-1 disk**, not NFS; salvaged 2026-06-30 after the NFS EIO
    PANIC, see `docs/zot-registry.md`). `/nfs/dockermaster/docker/rundeck/dbdata` is a stale copy
  - Purpose: Database backend for Rundeck

#### Monitoring stack (Prometheus)

- `prometheus-prometheus-1` — `prom/prometheus:latest`
  - Network: internal `prometheus_back-tier` bridge; host-published `:9090`
  - Purpose: Metrics TSDB (single instance)
- `prometheus-alertmanager-1` — `prom/alertmanager`
  - Purpose: Alert routing
- `prometheus-cadvisor-1` — `gcr.io/cadvisor/cadvisor`
  - Purpose: Container resource metrics
- `prometheus-node-exporter-1` — `quay.io/prometheus/node-exporter:latest`
  - Purpose: Host metrics

#### SNMP Exporter (standalone)

- **snmp-exporter** — `quay.io/prometheus/snmp-exporter:v0.30.1`
  - Network: `docker-servers-net` (192.168.59.29)
  - Terraform: `portainer_stack.snmp_exporter`
  - Purpose: SNMP metrics for network devices (pfSense, Synology, Raritan)

#### DNS tier

- **pihole-2-pihole-1** — `pihole/pihole:2025.10.0`
  - Network: `docker-servers-net` macvlan at 192.168.59.50
  - Terraform: `portainer_stack.pihole_2` in `terraform/portainer/stacks.tf`
  - Compose template: `terraform/portainer/stacks/pihole-2.yml.tftpl`
  - dnsmasq.d records injected via Docker Compose `configs: content:` from
    `pihole/dnsmasq.d/{04-d-lcamaral-com,05-home,06-host-overrides}.conf`
  - Env: `FTLCONF_dns_listeningMode=all`,
    `FTLCONF_dns_upstreams=192.168.4.1` (pfSense)
  - **HA:** 2 of 3 pihole instances
  - Purpose: Authoritative DNS + ad-blocking for SRVAN-local clients

#### Ancillary

- **portainer-agent** — `portainer/agent:2.39.1`
  - Network: `docker-servers-net` (192.168.59.34)
  - Purpose: Portainer agent for managing ds-1 from the central Portainer

- **watchtower** — `containrrr/watchtower:latest`
  - Purpose: Local image auto-updater

---

## dockerserver-2 (VM 124)

### System info

- **Host**: dockerserver-2 (Proxmox VM 124)
- **OS**: Ubuntu 24.04.4 LTS (kernel 6.8.0-107-generic)
- **CPU**: 10 cores
- **RAM**: 23 GB
- **Storage**: 113 GB (`/dev/sda2`, 28% used)
- **Network**:
  - LAN: 192.168.48.46/20 (ens19)
  - Macvlan shim: 192.168.59.33/32 (`server-net-shim`)
- **Role**: Workloads + HA peers

### Running containers

#### Edge tier

- **rproxy-3** — `nginx:1.29-otel`
  - Networks: `docker-servers-net` (192.168.59.49) + local `rproxy` bridge (172.18.0.3)
  - **HA:** 3 of 3 (shared vhost.d via NFS)
  - Purpose: Nginx reverse proxy replica

- **cloudflare-tunnel-3** — `cloudflare/cloudflared:latest`
  - Network: local `rproxy` bridge (172.18.0.2)
  - **HA:** replica 3 of 3 for tunnel `bologna`
  - Purpose: Tunnel to local Nginx on this host

#### Backing services

- **vault-3** — `hashicorp/vault:1.21`
  - Network: `docker-servers-net` (192.168.59.15)
  - **HA:** Raft node 3 of 3 (voter)
  - Purpose: Vault cluster peer

- **minio-2-minio-1** — `docker.io/pgsty/silo:RELEASE.2026-11-12T00-00-00Z`
  - Image: PGSTY Silo (MinIO fork), pinned by digest since 2026-12-05
  - Network: `docker-servers-net` (192.168.59.37)
  - Volumes: `/nfs/dockermaster/docker/MinIO/minio-2-data` (NFS, since 2026-05-27)
  - **HA:** site replication peer 2 (bidirectional active-active)
  - Purpose: MinIO S3 replica

- **twingate-golden-mussel** — `twingate/connector:1`
  - Network: `docker-servers-net` (192.168.59.24)
  - **HA:** 2 of 2 Twingate connectors
  - Purpose: Zero-trust remote access connector

#### Workloads (single instance)

- **freeswitch** — `ghcr.io/patrickbaus/freeswitch-docker`
  - Network: `docker-servers-net` (192.168.59.40)
  - Purpose: VoIP / SIP softswitch (stateful — single by design)

- **hbbs** — `rustdesk/rustdesk-server:latest`
  - Network: `docker-servers-net` (192.168.59.10)
  - Purpose: RustDesk ID / rendezvous server

- **hbbr** — `rustdesk/rustdesk-server:latest`
  - Network: `docker-servers-net` (192.168.59.11)
  - Purpose: RustDesk relay server

- **nomad** (`nomad_admin`, `nomad_mysql`, `nomad_redis`, `nomad_disk_collector`,
  `nomad_embed_ollama`, `nomad_cli_proxy_api`, `nomad_litellm`, `nomad_remote_ai_init`, plus
  `nomad_dozzle`, `nomad_docker_readonly`, and DooD-spawned `nomad_qdrant`)
  - Network: `docker-servers-net` (`.60` for `nomad_admin`, `.61` for `nomad_dozzle`),
    `project-nomad_default` bridge, and private internal `logs` bridge
  - Compose: `dockermaster/docker/compose/nomad/docker-compose.yml.tftpl`
  - Terraform: `portainer_stack.nomad` in `terraform/portainer/stacks.tf`
  - Storage: `/nfs/dockermaster/nomad/storage` (bulk ZIMs/KB/Qdrant),
    `/opt/project-nomad/{mysql,redis,ollama,cli-proxy-api}` (local SSD)
  - URL (internal): <https://nomad.d.lcamaral.com>
  - Logs/metrics: <https://nomad.d.lcamaral.com/logs/>; built-in HTTP `:9999` link redirects here
  - Purpose: Offline-first knowledge/education server (Project NOMAD) with local Ollama embeddings
    (`nomic-embed-text:v1.5`) + LiteLLM routing chat through CLIProxyAPI (Google/Antigravity subscription OAuth)
  - Spec: `docs/superpowers/specs/2026-11-13-project-nomad-deployment-design.md`

- **nomad-embedding-eval** (`nomad_eval_ollama`, `nomad_embedding_eval`)
  - Terraform: `portainer_stack.nomad_embedding_eval`
  - Network: separate Compose bridge, no published ports or production connections
  - Storage: separate local named volumes `models` and `results`
  - Limits: Ollama 4 CPUs / 6 GiB; runner 0.5 CPU / 128 MiB
  - Purpose: one-shot Nomic-vs-BGE-M3 smoke benchmark; no production model/index changes
  - Guide: `docs/nomad-observability-and-embedding-eval.md`

#### Ancillary

- **portainer-agent** — `portainer/agent:2.39.1`
  - Network: `docker-servers-net` (192.168.59.59; .46 collided with otel-collector, then .42 with
    pihole-exporter-2; moved 2026-11-05)
  - Purpose: Portainer agent for managing ds-2 from the central Portainer

---

## Network / IP assignments (`docker-servers-net`, 192.168.59.0/26)

| IP | Container | Host |
| --- | --- | --- |
| .1 | gateway / dockermaster macvlan shim | dm |
| .2 | portainer | dm |
| .3 | bind-dns-bind9-1 | dm |
| .4 | `github-runner-homelab` | ds-1 |
| .5 | zot | dm |
| .6 | calibre-web | ds-1 |
| .7 | calibre | ds-1 |
| .9 | vault-2 | ds-1 |
| .10 | hbbs (RustDesk ID) | ds-2 |
| .11 | hbbr (RustDesk relay) | ds-2 |
| .12 | twingate-sepia-hornet | ds-1 |
| .13 | keycloak | dm |
| .14 | postfix-relay | dm |
| .15 | vault-3 | ds-2 |
| .16 | registry (legacy, cool-off) | dm |
| .17 | minio-minio-1 | ds-1 |
| .18 | homelab-portal | dm |
| .22 | rundeck | ds-1 |
| .23 | postgres-rundeck | ds-1 |
| .24 | twingate-golden-mussel | ds-2 |
| .25 | vault | dm |
| .28 | rproxy (edge 1/3) | dm |
| .29 | snmp-exporter | ds-1 |
| .33 | server-net-shim (ds-1 & ds-2 host shim) | ds-1, ds-2 |
| .34 | portainer-agent | ds-1 |
| .37 | minio-2-minio-1 | ds-2 |
| .38 | homelab-portal-2 | ds-1 |
| .39 | Grafana | dm |
| .40 | freeswitch | ds-2 |
| .43 | keycloak-2 | ds-1 |
| .44 | keycloak-db-0 | dm |
| .46 | portainer-agent | ds-2 |
| .48 | rproxy-2 (edge 2/3) | ds-1 |
| .49 | rproxy-3 (edge 3/3) | ds-2 |
| .50 | pihole-2 | ds-1 |
| .53 | `github-runner-craftaudible` | ds-1 |
| .54 | keycloak-db-1 | ds-1 |
| .60 | nomad_admin | ds-2 |
| .61 | nomad_dozzle | ds-2 |

## Removed services (since last refresh)

The following services were present in the pre-HA inventory and have been removed or superseded:

| Service | Reason |
| --- | --- |
| chisel | Removed — replaced by Twingate + Cloudflare tunnel |
| ldap-lcamaral-com (openldap, lemonldap, phpldapadmin) | Removed — superseded by Keycloak |
| `elasticsearch` | Removed |
| `nas-solr`, `nas-tika` | Removed from dockermaster (NAS search now handled differently) |
| `ansible-observability`, `docker-dns`, `docker-vault`, `litellm`, `n8n-stack`, `puppet` | Removed (were already stopped) |
| vault on NAS | Superseded by 3-node Vault Raft cluster |
| ocr-photo-tag on NAS | Removed (non-portable) |
| paperless-ngx on NAS | Removed — zombie stack (endpoint 6) deleted in commit `43dde4b` |
| ollama on ds-1 (`.53`) | Removed — stopped for months; sole planned consumer (Honcho) never deployed |

## Terraform-managed Portainer stacks

Authoritative list in `terraform/portainer/stacks.tf`:

| Stack | Endpoint |
| --- | --- |
| `zot` | dm |
| `docker-registry` (legacy, cool-off) | dm |
| `cloudflare-tunnel`, `cloudflare-tunnel-2`, `cloudflare-tunnel-3` | dm, ds-1, ds-2 |
| `bind-dns` | dm |
| `reverse-proxy`, `reverse-proxy-2`, `reverse-proxy-3` | dm, ds-1, ds-2 |
| `vault`, `vault-3` (vault-2 runs alongside) | dm, ds-2 (+ ds-1) |
| `twingate-a`, `twingate-b` | ds-1, ds-2 |
| `calibre` | ds-1 |
| `github-runner` | ds-1 |
| `github-runner-craftaudible` | ds-1 |
| `rust-server` | ds-2 |
| `nomad` | ds-2 |
| `nomad-embedding-eval` | ds-2 |
| `la-rundeck` | ds-1 |
| `prometheus` | ds-1 |
| `watchtower`, `watchtower_dm` | ds-1, dm |
| `minio`, `minio-2` | ds-1, ds-2 |
| `freeswitch` | ds-2 |
| `keycloak-db-0`, `keycloak-db-1` | dm, ds-1 |
| `keycloak`, `keycloak-2` | dm, ds-1 |
| `postfix-relay` | dm |
| `homelab-portal`, `homelab-portal-2` | dm, ds-1 |
| `grafana` | dm |
| `snmp-exporter` | ds-1 |
| `cadvisor-dm` | dm |
| `node-exporter-dm` | dm |
| `pihole-exporter-1` | dm |
| `pve-exporter` | dm |
| `thanos-query` | dm |
| `pihole-2` | ds-1 |
| `pihole-3` | nas |
| `openspeedtest` | nas |
| `netbootxyz` | nas |
| `twingate-nas` | nas |
| `node-exporter-nas` | nas |

Portainer itself (on dm, `192.168.59.2`) is bootstrap and not Terraform-managed.

## Notes

- All `.cf.lcamaral.com` traffic enters via Cloudflare tunnel → nearest
  cloudflared replica → local Nginx on the same host.
- All `.d.lcamaral.com` traffic is LAN-only; bind9 returns 3 A records for
  HA vhosts (`.28`, `.48`, `.49`).
- HA failure modes and tested failover scenarios: see `docs/ha-architecture.md`.
