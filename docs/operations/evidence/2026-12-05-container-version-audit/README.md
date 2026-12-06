# Container version audit, 2026-12-05

- Collected: 2026-12-05T01:16Z to 01:50Z (2026-12-04 evening MST). Read-only. No change was made to any host.
- Collected by: pi agent.
- Declared source: `origin/main` at `1b23bdd` (`terraform/portainer/stacks/*`). The local `main` checkout is stale (`9fd0dca`), so it was not used.
- Raw data: `raw/*-containers.txt` (`docker inspect`, no env vars), `raw/images-on-disk.txt` (`docker images`).

## Scope

Checked live: dockermaster (Docker 29.4.0, 24 running), dockerserver-1 (29.3.1, 27 running), dockerserver-2 (29.3.1, 25 running, 5 exited), NAS (24.0.2, 10 running).
Not checked: Proxmox VM/LXC list (`qm`/`pct` not found over ssh), the Omada VM, Home Assistant, container internals beyond the labels named here, CVE feeds.

## Sources for "latest"

| Source | Query |
|---|---|
| GitHub releases | `gh api repos/<owner>/<repo>/releases/latest` (2026-12-05T01:16Z) |
| Docker Hub | `hub.docker.com/v2/repositories/<repo>/tags` (tag exists and its `last_updated`) |
| quay.io | `quay.io/api/v1/repository/<repo>/tag/?specificTag=<tag>` |

A GitHub release does not prove an image tag exists. Tags were checked on the registry for: prometheus, alertmanager, thanos,
node-exporter, blackbox, snmp-exporter, postgres-exporter (quay); grafana/grafana, redis, pve-exporter, portainer, cloudflared,
dozzle, qdrant, ollama (Docker Hub). Not tag-checked: karma, zot, cadvisor, otel-collector, litellm, kolibri, project-nomad,
docker-socket-proxy, rustdesk (version taken from the GitHub release only).

## Direct observations that drive the priorities

1. **Watchtower is not delivering updates.** Containers labelled `watchtower.enable=true` run old images:
   cloudflared (image built 2026-03-09, Docker Hub tag updated 2026-12-03), calibre-web (0.6.26-ls378, 0.6.27 exists since 2026-11-29),
   rustdesk (1.1.15, 1.1.16 since 2026-07-20), boky/postfix (built 2026-01-01), openspeedtest on NAS (built 2025-01-08),
   minio (2025-09-07). Watchtower itself is `containrrr/watchtower:latest` = 1.7.1, built 2023-11-11, `DOCKER_API_VERSION=1.40`,
   on Docker 29.x. Logs since the 2026-11-22 restart show only start-up lines and no `Session done`. The log window is short, so
   the cause is unknown (hypothesis: API-only mode never triggered, or the old client fails against Docker 29).
2. **`minio/minio:latest` is frozen.** Running `RELEASE.2025-09-07T16-13-09Z` (ds-1 and ds-2). The GitHub latest release is
   `RELEASE.2025-10-15T17-29-55Z`. The Docker Hub API answers "object not found" for `minio/minio` tags. There is no newer image to pull from that repo.
3. **`bitnamilegacy/postgresql-repmgr:17.6.0`** (Keycloak DB pair). The `bitnamilegacy` repo last updated 2025-08-27. It gets no more updates.
4. **Three rproxy containers run three different builds of `nginx:1.29-otel`** (image ids `ae7ce762…` dm, `af25cb0e…` ds-1, `2e738a96…` ds-2;
   created 2026-04-07, 2026-04-07 (different size), 2026-05-08). Docker Hub now lists `1.30.8-otel` (stable) and `1.31.10-otel` (mainline).
5. **Keycloak 26.3.5** (image built 2025-09-25) vs 26.8.2.
6. **Rundeck runs `5.17.0-SNAPSHOT`** in a custom image (`la-rundeck:latest`); upstream release is 6.3.0.
7. **Nomad stack on ds-2** has 5 exited containers (`nomad_app_urls_init`, `nomad_remote_ai_init` are one-shot init jobs; `nomad_embedding_eval`,
   `nomad_eval_ollama`, `nomad_eval_reranker` are an eval stack). Also `freeswitch` was recreated 2026-11-27 after the compromise; forensic image
   `forensics/freeswitch-compromised:2026-11-27` is still on disk.
8. Declared vs live: all pinned images match `origin/main`. `orbital-sync:1.5.0` is declared but no container runs on the hosts checked.
   Portainer server (dm) and four agents all run 2.45.3. Not in `stacks/`: `portainer`, Nomad stack, NAS `portainer-agent`.

## Hypotheses and unknowns

- Whether each old version has an exploitable CVE was not checked. The security notes below are from release age, not from advisories.
- Upgrade-note content (Vault 2.x, Keycloak 26.4-26.8, otel-collector 0.110 to 0.166, Grafana 13.0 to 13.3, Dozzle 11, qdrant 1.16 to 1.20)
  was not read. Each needs that read before a PR.
