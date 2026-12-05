# Watchtower: move to the maintained fork and alert on missed scans, 2026-12-05

- Collected: 2026-12-05T02:38Z to 02:50Z by the pi agent `p0-watchtower`. Read-only until the PR merges.
- Task: P0 item 1 of the [container version audit](../2026-12-05-container-version-audit/update-priority-list.md).
- Raw data: [`raw/`](raw/). No tokens are in these files.

## Scope

Checked: Watchtower on dockermaster (dm) and dockerserver-1 (ds-1). The labels of all containers on dm, ds-1 and dockerserver-2 (ds-2).
The live `/v1/metrics` output. The history in Prometheus `prometheus-1` (192.168.59.19). GitHub and Docker Hub for both images.
Not checked: the NAS containers, the fork source code beyond its docs and `go.mod`, CVE feeds.

## Live state before the change (observed)

| Item | ds-1 | dm |
|---|---|---|
| Image | `containrrr/watchtower:latest` (1.7.1) | same |
| Docker server | 29.3.1, API 1.54, min API 1.40 | 29.4.0, API 1.54, min API 1.40 |
| `DOCKER_API_VERSION` | `1.40` (pinned) | `1.40` (pinned) |
| `WATCHTOWER_SCHEDULE` | `0 30 4 * * *` | `0 0 4 * * *` |
| Periodic polls | `true` (from PR #223) | `true` |
| Last session | 2026-12-04 18:31 MST, HTTP API trigger, Scanned=7 Updated=3 Failed=0 | 18:27 MST, HTTP API trigger, Scanned=4 Updated=1 Failed=0 |
| Next scheduled run | 2026-12-05 04:30 MST | 2026-12-05 04:00 MST |

Command: `ssh <host> 'docker inspect watchtower ...; docker version; docker logs --since 72h watchtower'`. Log: [`raw/pre-change-logs.txt`](raw/pre-change-logs.txt).

What the 2026-12-04 runs did:

- ds-1 updated `cloudflare-tunnel-2`, `twingate-sepia-hornet` and `calibre-web`.
- dm updated `cloudflare-tunnel-cloudflare-1`.
- `minio-minio-1`: pull denied. `minio/minio` has no image to pull. Watchtower still counts it as Failed=0.
- `homelab-portal`, `homelab-portal-2`: Zot asks for credentials, and Watchtower has none. They are skipped.
- `postgres-rundeck`, `postfix-relay`: pinned by digest, so nothing changes.

### Containers with the Watchtower label (observed 2026-12-05T02:39Z)

`true` = Watchtower updates it. The "Newer image?" column is from the audit, rechecked only where noted.

| Host | Container | Image | Created (UTC) | Newer image? |
|---|---|---|---|---|
| ds-1 | calibre-web | `lscr.io/linuxserver/calibre-web:latest` | 2026-12-05 01:30 | Updated by the 12-04 run |
| ds-1 | cloudflare-tunnel-2 | `cloudflare/cloudflared:latest` | 2026-12-05 01:30 | Updated by the 12-04 run |
| ds-1 | twingate-sepia-hornet | `twingate/connector:1` | 2026-12-05 01:30 | Updated by the 12-04 run |
| ds-1 | github-runner-homelab | `myoung34/github-runner:2.338.2` | 2026-11-05 | No. Fixed tag, already the newest runner |
| ds-1 | homelab-portal-2 | `zot.d.lcamaral.com/homelab/homelab-portal:latest` | 2026-11-06 | Not checked (Zot needs credentials) |
| ds-1 | minio-minio-1 | `minio/minio:latest` | 2026-04-12 | None on Docker Hub (P0 item 2) |
| ds-1 | postgres-rundeck | `postgres:17.9@sha256:7ad9…` | 2026-11-08 | Digest pin, Watchtower cannot move it |
| dm | cloudflare-tunnel-cloudflare-1 | `cloudflare/cloudflared:latest` | 2026-12-05 01:27 | Updated by the 12-04 run |
| dm | homelab-portal | `zot.d.lcamaral.com/homelab/homelab-portal:latest` | 2026-11-06 | Not checked (Zot needs credentials) |
| dm | postfix-relay | `boky/postfix@sha256:aafc…` | 2026-11-11 | Digest pin, Watchtower cannot move it |
| dm | registry | `registry:2` | 2026-04-30 | Not checked. Legacy registry |
| ds-2 | cloudflare-tunnel-3 | `cloudflare/cloudflared:latest` | 2026-04-27 | Yes. **ds-2 has no Watchtower** |
| ds-2 | hbbs, hbbr | `rustdesk/rustdesk-server:latest` | 2026-04-12 | Yes (1.1.16). **ds-2 has no Watchtower** |
| ds-2 | minio-2-minio-1 | `minio/minio:latest` | 2026-11-05 | None on Docker Hub |
| ds-2 | twingate-golden-mussel | `twingate/connector:1` | 2026-10-18 | Not checked. **ds-2 has no Watchtower** |

All other containers on the three hosts have the label set to `false`. Raw list: `docker ps -a` plus `docker inspect`
(name, label, image, created) on each host.

### Live metrics (observed 2026-12-05T02:39Z)

`curl -H 'Authorization: Bearer <token from Vault>' http://<ip>:8080/v1/metrics`:

```text
192.168.59.36 (ds-1): watchtower_containers_failed 0, watchtower_containers_scanned 7,
  watchtower_containers_updated 3, watchtower_scans_skipped 0, watchtower_scans_total 1
192.168.59.33 (dm):   watchtower_containers_failed 0, watchtower_containers_scanned 4,
  watchtower_containers_updated 1, watchtower_scans_skipped 0, watchtower_scans_total 1
```

Prometheus has the same series (`up{job="watchtower"}` = 1 on both). Over the 7-day retention, `max(watchtower_scans_total)` was 0 until
the 2026-12-04 trigger. A scan counter at 0 for days was visible in Prometheus, but no rule looked at it.

## Image choice (observed 2026-12-05T02:39Z)

| Check | `containrrr/watchtower` | `nickfedor/watchtower` |
|---|---|---|
| GitHub repo | archived (`gh api repos/containrrr/watchtower`) | `nicholas-fedor/watchtower`, active, last push 2026-12-05 |
| Last release | v1.7.1, 2023-11-11 | v1.24.3, 2026-11-30. Also 1.24.2 (11-25), 1.24.1 (11-18), 1.24.0 (11-04) |
| License | Apache-2.0 | Apache-2.0 |
| Docker client | old, needs the `1.40` pin here | `github.com/moby/moby/client v0.6.3`, API `v1.57.0`. Default: negotiates the version |
| Image tag | `latest` | `1.24.3`, index digest `sha256:849df619…4187`, amd64 and arm64 |
| Labels | `com.centurylinklabs.watchtower.*` | same labels |
| Schedule | 6-field cron | 5 or 6 fields |
| Periodic polls with HTTP API | `WATCHTOWER_HTTP_API_PERIODIC_POLLS` | same variable, default `false` |
| HTTP API | `HTTP_API_UPDATE`, `HTTP_API_METRICS` | `WATCHTOWER_HTTP_API_ENDPOINTS=update,metrics`. The old variables still work but are deprecated |
| Token | `WATCHTOWER_HTTP_API_TOKEN`, bearer | same |
| Metrics | `/v1/metrics` | `/v1/metrics`. Same names, plus `watchtower_scans_failed_total`. `watchtower_scans_skipped` becomes `watchtower_scans_skipped_total` |

Sources: the fork docs at tag `v1.24.3` (`docs/configuration/http-api`, `docs/http-api/endpoints/metrics`, `docs/http-api/endpoints/update`,
`docs/configuration/scheduling`, `docs/configuration/docker-connection`, `docs/configuration/container-selection`), `go.mod`,
the Docker Hub tags API, and the registry manifest (`docker-content-digest` header).

Decision: use `nickfedor/watchtower:1.24.3@sha256:849df619…`. No repo dashboard or rule uses `watchtower_scans_skipped`, so the rename breaks nothing.
Defaults with a non-off value were checked: stop timeout 30s, poll interval (unused, the schedule wins), API autonegotiation, CPU copy mode `auto`. None changes behaviour here.

## Change in this PR

1. `terraform/portainer/stacks/watchtower.yml`: new image pinned by tag and digest, `DOCKER_API_VERSION` removed,
   `WATCHTOWER_HTTP_API_ENDPOINTS=update,metrics` in place of the two deprecated variables.
2. `terraform/portainer/locals.tf`: new rule group `watchtower`:
   - `WatchtowerNoScan`: no scan in 36 h, no counter reset in 36 h, and the series existed 36 h ago. `for: 1h`.
   - `WatchtowerScannedNothing`: the last scan saw 0 containers. `for: 1h`.
   - `WatchtowerScrapeDown`: `up{job="watchtower"} == 0` for 30 min.

Checks:

- `promtool check rules`: 50 rules, SUCCESS. `promtool test rules` [`raw/promtool-test.yml`](raw/promtool-test.yml): SUCCESS.
  The test covers these cases: a counter stuck at 0, a daily scan, a restart and a new instance.
  It also covers 0 scanned and a scrape failure.
- The `WatchtowerNoScan` expression on live Prometheus: at 2026-12-03T12:00Z it returns `watchtower-dm` and `watchtower-ds1`.
  At 2026-12-05T02:45Z it returns nothing. So the rule catches the outage seen before PR #223.
- `terraform plan` on `origin/main` `bcba89f` ([raw](raw/plan-origin-main-bcba89f.txt)) already shows 4 changes that are not from this PR:
  `alertmanager_1`, `freeswitch`, `keycloak_db_0`, `minio_2`. The feature plan ([raw](raw/plan-feature-branch.txt)) adds only
  `watchtower`, `watchtower_dm`, `prometheus`, `prometheus_2`.

## Rollout plan

Apply from merged `main` with `-target`, one host at a time: `portainer_stack.watchtower` (ds-1) first, then `portainer_stack.watchtower_dm`,
then `portainer_stack.prometheus` and `portainer_stack.prometheus_2`. After each Watchtower apply, trigger `POST /v1/update` and wait for `Session done`.
Rollback: revert the PR and apply the same targets. The old image is still on both hosts.

## Risks seen (hypotheses, for the coordinator)

- ds-2 runs no Watchtower, but 5 of its containers carry `enable=true` (cloudflare-tunnel-3, hbbs, hbbr, minio-2, twingate-golden-mussel). They never auto-update.
- `github-runner-homelab` has `enable=true`. A tag move can restart it during a CI job at 04:30. The tag is fixed (`2.338.2`), so the risk is low.
- `minio` on ds-1 fails to pull on every run but counts as Failed=0. `WatchtowerScannedNothing` and `WatchtowerNoScan` do not catch that.

## Results after the apply

To be added after the merge.
