# ⛔ Operating non-negotiables (read first)

**Before ANY infrastructure change, read [`.claude/operating-rules.md`](.claude/operating-rules.md).** In short:

- **GOLDEN RULE: no billable or new cloud resources without explicit acceptance.** Never add anything
  that can create a bill. Any new cloud-type resource needs acceptance, even a free one. The user must
  say yes to that named resource in this session. Save the evidence first (section 0).

- **RULE #1 — PR → merge → apply from `main`.** Mandatory for every AI agent and every session.
  Branch from `origin/main` → commit → PR → all required CI checks green → squash-merge →
  apply **only from a clean checkout of merged `main`**, applying only this PR's diff
  (`-target`; report any other drift) → verify, commit the evidence locally, and post a
  summary on the PR. Never apply from a feature branch and never change live infra before
  merge. The local clone is the repo: a local commit saves evidence with no PR. Open a PR only
  to change `main` (anything you apply, and sources, scripts, rules or docs for `main`). Never
  open an evidence-only PR. Break-glass only with explicit user approval, followed by a
  `post-hoc` PR in the same session.
- **IaC only — and IaC is NOT only Terraform.** Portainer/Cloudflare/Vault → `terraform/`;
  **pfSense + hosts → `pfsense/*.yml` + `pfsense/scripts/` applied via `scripts/sync-*.py`**;
  Rundeck → `rundeck/jobs/` **(NOT IMPLEMENTED — verified 2026-08-18: Rundeck runs on ds-1 but no
  `rundeck/` directory exists on any branch, so its jobs are live and unversioned)**.
  Never SSH-edit `config.xml`, run `write_config`, or hand-place cron/scripts.
- **Destructive / host / network changes** (link bounce, `pfctl -F`, `docker rm -f`, VM/LXC stop,
  reboot): present options + rollback, get explicit approval **first**.
- **Parked projects** — read `docs/projects/README.md` at session start, when you re-anchor, and before work
  on a listed area. Never delete a parked project's branch; it can be the only copy.
- **Re-anchor when the session gets long** — scope creep dilutes these rules; stop and re-read the
  file. `SessionStart` loads it; there is **no tool-time gate** (the IaC-guard `PreToolUse` hook was
  removed 2026-08-18), so these are self-enforced.

---

## Remote Servers

- Access proxmox (Linux) server with `ssh proxmox`
- For execute sudo on proxmox, set this first `SUDO_ASKPASS=$HOME/.config/bin/answer.sh`.
- Access NAS server (synology) with `ssh nas`
- Access dockermaster (Ubuntu Linux) server, repository of all home Docker container, with command `ssh dockermaster`
- For execute sudo on dockermaster, set this first `SUDO_ASKPASS=$HOME/.config/bin/answer`.
- Access pfsense (FreeBSD, main router/firewall/gateway/DNS/HAProxy/ACME) with `ssh pfsense`
  (port 3220, key-based auth, no username or password, runs as root). REST API at
  `https://pfsense.home.lcamaral.com/api/v2` (auth: `X-API-Key` header, token from Keychain
  `pfsense-api-token`). See `docs/network/pfsense.md`, `docs/network/pfsense-api.md`, and
  `pfsense-manage` skill.
- Containers can run on internal LAN using Docker-servers-net, and still have access to internet.
    {
        "Name": "Docker-servers-net",
        "Id": "42c3a8018724a236c20c1470c97a1aa7ddc8c69ff0a2c7f1a01cdedf8d428e3d",
        "Created": "2025-03-31T11:26:54.534393079-06:00",
        "Scope": "local",
        "Driver": "macvlan",
        "EnableIPv4": true,
        "EnableIPv6": false,
        "IPAM": {
            "Driver": "default",
            "Options": {},
            "Config": [
                {
                    "Subnet": "192.168.48.0/20",
                    "IPRange": "192.168.59.0/26",
                    "Gateway": "192.168.48.1",
                    "AuxiliaryAddresses": {
                        "host": "192.168.59.1"
                    }
                }
            ]
        },...
- GitHub runner service (GitHub-runner-homelab) is a Terraform-managed Portainer stack running on dockermaster for CI/CD.
- Vault server at <http://vault.d.lcamaral.com> (192.168.59.25) for secret management.
- Portainer at 192.168.59.2 for container management (Terraform-managed via `terraform/portainer/`).
- Grafana at <https://grafana.cf.lcamaral.com> (public via Cloudflare tunnel; this is its `root_url`
  and the Keycloak OIDC callback host). LAN alias: <https://grafana.d.lcamaral.com>.
- Container registry: **Zot** at <https://zot.d.lcamaral.com> (LAN only; `homelab/*` images +
  pull-through cache for `docker.io`, `ghcr.io`, `quay.io`, `registry.k8s.io`, `gcr.io` under those prefixes).
  Terraform-managed Portainer stack `zot`; see `docs/zot-registry.md`. The old registry:2 at
  <https://registry.cf.lcamaral.com> is legacy (cool-off, no new pushes).

## Infrastructure as Code

**IaC is NOT only Terraform** — see `.claude/operating-rules.md` for the full
surface → source → apply map. Two layers:

- **Terraform** (Portainer stacks, Cloudflare, Vault config) under `terraform/`, independent state per domain:
  - `terraform/cloudflare/` -- Zone, DNS, tunnel, DreamHost wildcard (Cloudflare + DreamHost providers)
  - `terraform/circunflexo/` -- circunflexo.com DNS on DreamHost (DreamHost provider only; independent domain)
  - `terraform/portainer/` -- Portainer stacks, settings (Portainer provider)
  - `terraform/vault/` -- Secret engines, policies (Vault provider)
  - `terraform/modules/cf-service/` -- Reusable module for `*.cf.lcamaral.com` services
  - See `terraform/README.md` for full auth, workflows, and credentials reference.
- **pfSense + hosts are NOT Terraform-managed** — change them via repo declarative sources + sync
  scripts, never direct `config.xml`/SSH writes:
  - pfSense cron → `pfsense/cron-jobs.yml` (`scripts/sync-pfsense-cron-jobs.py`)
  - pfSense scripts (e.g. node_exporter collectors) → `pfsense/scripts/` (`scripts/sync-pfsense-scripts.py`)
  - pfSense ACME hooks → `pfsense/acme-actions.yml`; host overrides → `pfsense/host-overrides.yml` (`scripts/sync-host-*.py`)
  - pfSense firewall limits → `pfsense/firewall-limits.yml`; tunables + PHP memory → `pfsense/system-tunables.yml`
  - pfSense REST API package (removed by every upgrade) → `pfsense/restapi.yml` (`scripts/sync-pfsense-restapi.py`)
  - pfSense NordVPN client for the NAS P2P host → `pfsense/nordvpn.yml` (`scripts/sync-pfsense-nordvpn.py`;
    token in Keychain `nordvpn-access-token` — see `docs/network/nordvpn-nas.md`)
  - Rundeck jobs → `rundeck/jobs/*.yaml` (API import, see `rundeck/README.md`)
  - NAS kernel tuning → `nas/tuning/sysctl.yml` (`scripts/sync-nas-tuning.py`; DSM boot hook in
    `/usr/local/etc/rc.d/`, never `/etc/sysctl.conf` — see `nas/tuning/README.md`)

## DNS and Cloudflare Tunnel

- Domain `lcamaral.com` is registered at DreamHost (authoritative NS: ns1/ns2/ns3.dreamhost.com).
- Cloudflare zone is **partial** (CNAME setup, Free plan) -- DreamHost remains authoritative.
- Wildcard `*.cf.lcamaral.com` on DreamHost CNAMEs to Cloudflare edge for subdomain delegation.
- Cloudflare tunnel **bologna** routes `*.cf.lcamaral.com` traffic to `nginx-rproxy:443` on dockermaster.
- Tunnel uses `noTLSVerify` for origin (Nginx certs are for `*.d.lcamaral.com`).
- Adding a new service: DNS record + tunnel ingress in `terraform/cloudflare/`, Nginx vhost in the
  repo (`dockermaster/docker/compose/nginx-rproxy/vhost.d/`, rendered by `terraform/portainer`,
  then `scripts/portainer-redeploy.py` on each rproxy, one at a time), Portainer stack in
  `terraform/portainer/`; if the service needs secrets, add a `vault_kv_secret_v2` data source in
  `terraform/portainer/vault.tf`. Full steps: `terraform/cloudflare/README.md`.
- The Cloudflare API token has a **client IP allow-list**. Error `9109 Cannot use the access token
  from location` means pfSense WAN1's DHCP address changed. Only the user can fix it (dashboard),
  so report the IP and stop; see `terraform/cloudflare/README.md` -> Troubleshooting.
- SSL certs are auto-provisioned by Cloudflare (free, ~90-day rotation).

## Secret Management

- All secrets are centralized in Vault. macOS Keychain holds the Vault root token (`vault-root-token`) and
  the NAS sudo password (`nas-sudo-password`, also in Vault).
- **Keychain backup copies (outage fallback only).** Vault runs on the server VLAN. If `ix0` or that
  VLAN is down, Vault is unreachable and so are the credentials needed to repair the network.
  Vault stays the source of truth. Use these Keychain items only when Vault does not answer:
  - `omada-controller-backup` (account `lamaral`): Omada controller login.
  - `switch24a-backup` (account `admin`): switch24a login.
  - `switch24a-snmp-backup` (account `snmp_community`): switch24a SNMP community.

  Read one with `security find-generic-password -s <item> -a <account> -w`. Never print it into
  logs, evidence files or chat. After a password rotation in Vault, refresh the copy. See
  `docs/network/keychain-credential-backup.md`.
- Vault paths:
  - `secret/homelab/cloudflare` (API token + tunnel token)
  - `secret/homelab/dreamhost` (DreamHost API key)
  - `secret/homelab/portainer` (admin password)
  - `secret/homelab/twingate/sepia-hornet` (connector A tokens)
  - `secret/homelab/twingate/golden-mussel` (connector B tokens)
  - `secret/homelab/vault` (operational token)
  - `secret/homelab/calibre` (admin password)
  - `secret/homelab/github-runner` (GitHub PAT)
  - `secret/homelab/bind9/dnssec` (DNSSEC keys backup)
  - `secret/homelab/rundeck` (DB + storage converter passwords)
  - `secret/homelab/watchtower` (HTTP API token)
  - `secret/homelab/zot` (Zot registry admin user, password, htpasswd)
  - `secret/homelab/registry` (legacy registry:2 admin + htpasswd)
  - `secret/homelab/minio` (root user + password)
  - `secret/homelab/freeswitch` (ESL, SIP extension, calling card credentials)
  - `secret/homelab/switch24a` (TL-SG3428X core switch admin login)
  - `secret/homelab/omada-controller` (Omada V6 controller login, VM 100)
  - `secret/homelab/nas-sudo-password` (NAS sudo password, field `password`; use only with user acknowledgment)
  - `secret/homelab/esp32-fw-signing` (ECDSA-P256 key that signs the WiFi-probe firmware)
  - `secret/homelab/wifi-probe` (WiFi-probe API / OTA bearer tokens; managed with the submodule's `tools/probe-tokens.py`)
- Terraform vars are sourced from Vault at runtime, never stored in files.

## Docker Services Structure

- Current and valid services are stored at dockermaster:/nfs/dockermaster/Docker/<service_name>/
- Each service has its own directory with Docker-compose.yml and configuration files
- Services use Docker-servers-net macvlan network for internal LAN communication
- Secrets should be stored in Vault at <http://vault.d.lcamaral.com>
- GitHub runner has read-only access to /nfs/dockermaster/Docker for deployments

## Inventory

- Document all servers, VMs and Containers on the files: `inventory/servers.md`, `inventory/virtual-machines.md`, and `inventory/docker-containers.md`
- Document all commands used and versions available, identifying the servers, on the file: `inventory/commands-available.md`
- Current project status and documents must be stored at `docs` directory.
  - Create documents for architecture, CI/CD, special scripts and or translations.
- Inventory documentation should be on `inventory`
- Use memory tool mcp to register documentation tips, keywords or indexes

## General Instructions

- Use the MCP think-tool, documentation, context7, and filesystem as preferences.
- Keep an updated note of this project using MCP memory.
- Use any other MCP available that can improve the results or facilitate the task you are working with or planning.
- _Always plan the task and optimize on subtasks that can be executed in parallel. Then spinout
  subagents with very refined and detailed instructions to complete those tasks. Instruct these
  agents to always use sequentialthinking and any other MCP relevant to their tasks._
- Docker Compose use `docker compose` command. Always use the latest Docker ce version.
- Use memory MCP to enhance context before each task.
- Register entities, relations and notes about the project on memory MCP.
- Don't consider using frameworks, tools or systems that are under a paywall of any sort. Even if have a freetier.
- Use multiple sub-agents to perform tasks organized by to do. The agents must receive detailed
  instructions, use think-tool and Sonnet model.
- We use mise, and should use mise if a different version of npm or any tool is needed.
- Create branches for big changes
- Commit between feature implementations
- Keep branches for history, don't delete them unless commanded to do it
- Prefer to use GitHub MCP over gh command when possible
