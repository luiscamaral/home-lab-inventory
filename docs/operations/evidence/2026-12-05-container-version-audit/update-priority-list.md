# Container update priority list, 2026-12-05

Evidence: [README.md](README.md). Every change follows rule #1 (branch, PR, merge, apply from `main`). Stack source: `terraform/portainer/stacks/`.
"Target" is the newest stable tag found on 2026-12-05. Read the upgrade notes before each PR.

## P0: fix the update path and dead images first

| # | Container(s) | Host | Now | Target | Why / note |
|---|---|---|---|---|---|
| 1 | watchtower | dm, ds-1 | containrrr 1.7.1 (2023), API 1.40 | Decide: fix, replace, or drop | Labelled containers are stale (cloudflared, calibre-web, rustdesk, postfix). Find out why before trusting "auto". Pin tags afterwards. |
| 2 | minio, minio-2 | ds-1, ds-2 | `RELEASE.2025-09-07` (`:latest`) | No image on Docker Hub. Needs a decision | Frozen. Upstream has a newer release that has no matching image. Needs a replacement or a source build. Give the cost and choice to the user. |
| 3 | keycloak-db-0, keycloak-db-1 | dm, ds-1 | `bitnamilegacy/postgresql-repmgr:17.6.0` | Migrate to a maintained Postgres HA image | No updates since 2025-08. Large task. Backup first. |

## P1: internet-facing or auth, security fixes likely

| # | Container(s) | Host | Now | Target | Note |
|---|---|---|---|---|---|
| 4 | keycloak, keycloak-2 | dm, ds-1 | 26.3.5 | 26.8.2 | 5 minors behind. Auth for all services. Back up DB, then roll `keycloak-2` first. |
| 5 | rproxy, rproxy-2, rproxy-3 | dm, ds-1, ds-2 | `nginx:1.29-otel` (3 builds) | `1.30.8-otel` (stable) | One tag, three builds. Pin the exact tag. Redeploy one at a time. |
| 6 | cloudflare-tunnel (x3) | dm, ds-1, ds-2 | `:latest`, built 2026-03-09 | `2026.12.0`, pinned | Public ingress. Roll one tunnel at a time. |
| 7 | cli-proxy-api | ds-2 | v8.0.71 | v8.1.15 | Holds AI-provider auth. 80+ releases behind. |
| 8 | litellm | ds-2 | v1.108.8 | v1.112.2 | API gateway with keys. |
| 9 | rustdesk hbbs/hbbr | ds-2 | 1.1.15 (`:latest`) | 1.1.16, pinned | Remote-access relay. |
| 10 | freeswitch | ds-2 | 1.10.12 digest pin | Investigate | Recreated after the 2026-11-27 compromise. Do not bump blind. Update only inside the incident plan. |

## P2: core services, plan a window

| # | Container(s) | Host | Now | Target | Note |
|---|---|---|---|---|---|
| 11 | vault, vault-2, vault-3 | dm, ds-1, ds-2 | 1.21 (image 1.21.4, 2026-03) | 1.21.x patch first, then 2.2.2 | 2.x is a major. Read notes. Snapshot first. Standbys first, leader last. |
| 12 | pihole-2, pihole-3 | ds-1, NAS | 2026.06.0 | 2026.11.0 | Update one at a time. Keep DNS HA. A `pihole-1` exporter runs on dm, but no pihole-1 container was found on the four hosts checked. Where it runs is unknown. |
| 13 | portainer + 4 agents | dm, ds-1, ds-2, NAS | 2.45.3 | 2.45.4 | Server first, then agents. |
| 14 | zot | dm | v2.1.22 | v2.1.23 | Patch. |
| 15 | postgres-rundeck | ds-1 | 17.9 | 17.12 | Patch. Update the digest pin. |
| 16 | rundeck (la-rundeck) | ds-1 | 5.17.0-SNAPSHOT | 6.3.0 | A snapshot build in production. Major. Rebuild the custom image. |
| 17 | postfix-relay | dm | boky built 2026-01 (digest) | 5.2.1 | Re-pin digest. |
| 18 | homelab-portal x2 | dm, ds-1 | `:latest`, built 2026-04-10 | Rebuild on current base | Parked project, source unmerged (see `docs/projects/README.md`). Tell the user first. |
| 19 | github-runner-homelab, -craftaudible | ds-1 | 2.338.2 | none | Already the latest runner (v2.338.2). |

## P3: observability (low risk, batch in a few PRs)

| # | Container(s) | Now | Target | Note |
|---|---|---|---|---|
| 20 | grafana | grafana-oss 13.0.1 | `grafana/grafana:13.3.2` | The `grafana-oss` repo stops at 13.0.2. Change the repo name. Read 13.1 to 13.3 notes. |
| 21 | prometheus x2 | v3.11.2 | v3.16.0 | Read notes. |
| 22 | alertmanager x2 | v0.32.0 | v0.35.1 | |
| 23 | thanos x8 (sidecars, query, store, rule, compact) | v0.41.0 | v0.42.5 | Update all together, same tag. |
| 24 | node-exporter x4 | v1.11.1 | v1.13.1 | |
| 25 | cadvisor x4 | v0.55.1 | v0.61.1 | |
| 26 | blackbox-exporter | v0.28.0 | v0.29.1 | |
| 27 | snmp-exporter | v0.30.1 | v0.31.0 | Custom generator Dockerfile. Re-generate config. |
| 28 | postgres-exporter x3 | v0.19.1 | v0.21.1 | |
| 29 | pve-exporter | 3.8.2 | 3.12.0 | |
| 30 | nginx-exporter | 1.5.1 | 1.5.4 | |
| 31 | karma | v0.122 | v0.134 | |
| 32 | otel-collector | 0.110.0 | 0.166.0 | 56 minors. Config breaks are likely. Do last. |
| 33 | promtail | `:latest` (3.6.11) | Pin. Plan a replacement | Promtail is deprecated upstream. Not verified in this audit. |
| 34 | pihole-exporter x3 | `amonacoos/...:latest` | Pin the digest | Unversioned. |

## P4: Nomad stack (ds-2) and misc

| # | Container | Now | Target | Note |
|---|---|---|---|---|
| 35 | nomad_mysql | mysql 8.0 (8.0.46) | 8.4 LTS | 8.0 is end of life (April 2026). Needs a dump and a test. |
| 36 | nomad_redis | 7-alpine (7.2.17) | 8-alpine or latest 7.x | Check the app supports 8. |
| 37 | nomad_qdrant | v1.16.3 | v1.20.3 | Snapshot first. |
| 38 | nomad_embed_ollama | 0.40.16 | 0.40.21 | |
| 39 | nomad_dozzle | v10.0.7 | v11.6.0 | Major. |
| 40 | nomad_admin (custom fork) | v1.35.1-custom-macvlan | rebase on v1.35.2 | Needs a rebuild of the fork. |
| 41 | nomad_kolibri_2 | 0.19.4 | 0.19.5 | |
| 42 | nomad_docker_readonly | v0.5.0 | v0.6.0 | Check that the image tag exists. |
| 43 | calibre / calibre-web | v9.20.0-ls437 / 0.6.26-ls378 | calibre-web 0.6.27-ls412, pinned | calibre was bumped in PR #222. A sibling session owns this. |
| 44 | openspeedtest (NAS) | image from 2025-01 | v2.0.9, pinned | |
| 45 | nomad_kiwix_server, curl, busybox, python | 3.8.2, 8.23.0, 1.37.0, 3.13.18 | none | Current. |

## Clean-up candidates (not updates)

- ds-2 exited: `nomad_embedding_eval`, `nomad_eval_ollama`, `nomad_eval_reranker`. Remove only with approval.
- Old or unused images on hosts: `wyze-bridge`, `minio/mc`, `forensics/freeswitch-compromised` (keep until the incident closes), `nginx:1.27-alpine`.

## P0 outcome (closed 2026-12-06)

| # | Item | Result | PRs |
|---|---|---|---|
| 1 | Watchtower | The schedule was already fixed by #223. The image is now `nickfedor/watchtower:1.24.3`, pinned by digest, with three alerts. | #228, #232, #239, #243 |
| 2 | MinIO | Both sites run PGSTY Silo `RELEASE.2026-11-12`, pinned by digest. Lifecycle rules free about 590 GiB. The pre-window snapshot is deleted. | #227, #229, #235, #237, #244, #248, #250, #251, #252 |
| 3 | Keycloak DB | Both nodes run `homelab/postgres-repmgr:17.12-repmgr5.5.1-r1`. The old Bitnami data folders are deleted. | #233, #236, #240, #241, #245, #247 |

Note on finding 1: a sibling session found the cause and fixed it while this audit ran. The text of finding 1 shows the state at 2026-12-05 01:16Z.

Open follow-ups:

- minio-2 resync (239 blocks).
- Grafana 7-month query timeout.
- Keycloak DB witness and scheduled backups.
- Unapplied drift in `portainer_stack.alertmanager_1` and `portainer_stack.freeswitch`.
- P1 to P4 above.
