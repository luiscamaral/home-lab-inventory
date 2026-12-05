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

PR #228 was merged as `fe286e7`. The apply ran from a clean detached checkout of `fe286e7`, with the apply lock held.
State backup: `terraform.tfstate.backup-p0-watchtower-20261205T024920Z`. Output: [`raw/apply-output.txt`](raw/apply-output.txt).

| Time (UTC) | Step | Result (observed) |
|---|---|---|
| 02:49:32 | `apply -target=portainer_stack.watchtower` (ds-1) | 1 changed. Container recreated 02:49:43 with `nickfedor/watchtower:1.24.3@sha256:849df619…` |
| 02:49:45 | ds-1 start log | `Watchtower 1.24.3 using Docker API v1.54`, `HTTP API and periodic updates enabled`, next run 04:30 MST |
| 02:50:00 | `POST /v1/update` on ds-1 | `Update session completed` scanned=6 skipped=1 updated=0 failed=0. Only Watchtower was recreated |
| 02:50:23 | `apply -target=portainer_stack.watchtower_dm` (dm) | 1 changed. Container recreated 02:50:40. API v1.54, next run 04:00 MST |
| 02:51:01 | `POST /v1/update` on dm | `Update session completed` scanned=3 skipped=1 updated=0 failed=0. Only Watchtower was recreated |
| 02:51:25, 02:52:28 | `apply -target` `prometheus`, `prometheus_2` | 1 changed each. Portainer kept the old containers (Compose `configs:` change) |
| 02:56:31, 02:58:28 | `scripts/portainer-redeploy.py prometheus`, then `prometheus-2` (approved by the coordinator) | Both healthy. Rule group `watchtower` loaded, health ok |

Notes:

- The skipped container is `homelab-portal` / `homelab-portal-2`. Zot asks for credentials that Watchtower does not have.
- The new image logs `Update session completed`, not `Session done`.
- The new image exports more metrics, such as `watchtower_scans_failed_total` and `watchtower_containers_skipped`.
- `kcdb-reh-db-0` and `kcdb-reh-db-1` were created on dm at 02:49Z and 02:46Z. That was before the dm apply, so Watchtower did not create them.
- The plan after the apply ([raw](raw/plan-after-apply.txt)) shows only the 4 drift items that are not from this PR.
- Log after the apply: [`raw/post-apply-logs.txt`](raw/post-apply-logs.txt).

### The 192.168.59.33 conflict (observed)

After the prometheus-1 redeploy, `WatchtowerScrapeDown{instance="watchtower-dm"}` went pending on prometheus-1.
Raw: [`raw/dm-33-conflict.txt`](raw/dm-33-conflict.txt).

- ds-1's host shim `server-net-shim` holds `192.168.59.33/32`, MAC `02:00:00:00:00:21`.
  The source is `hosts/dockerserver-1/etc/systemd/network/10-server-net-shim.network`.
  watchtower-dm uses the same IP (MAC `26:42:24:c5:83:c0`).
- From prometheus-1, `192.168.59.33:8080` answers `307` to `/containers/`. That is ds-1's Portainer agent, not Watchtower.
- This is the known issue B.1 in `docs/monitoring-coverage-gap-2026-05-07.md`. A cached ARP entry hid it before the restart.
- Moving watchtower-dm to a new IP is not possible.
  All 61 addresses `192.168.59.2` to `.62` of the docker-servers-net pool are in use on dm, ds-1, ds-2 and the NAS.
  Raw: [`raw/servers-net-pool-usage.txt`](raw/servers-net-pool-usage.txt).
- The alert fired from prometheus-1 from 03:31:26Z. Alertmanager-1 held it as active, with an end time of 03:51:26Z.
- PR #232 (merged as `5d468a0`, applied 03:35Z, redeploy of `prometheus` only) removed the watchtower-dm target from prometheus-1.
- prometheus-2 also lost watchtower-dm at 03:41:36Z with the same `text/html` error.
  The ds-1 shim answers ARP on the whole L2, so prometheus-2 also reaches the wrong host at times. PR #232 is a partial fix.

### Fix: watchtower-dm on the dockermaster LAN address (PR #239)

Coordinator decision: keep the ds-1 shim as it is and add no IPs.
PR #239 (merged as `5e6b474`) gives watchtower-dm its own file `stacks/watchtower-dm.yml`.
That file has no `docker-servers-net` and publishes the API as `192.168.48.44:18080:8080`.
Both Prometheus replicas scrape `192.168.48.44:18080`, the way they already scrape node-exporter and cadvisor on dm.
It replaces PR #232 for prometheus-1.

| Time (UTC) | Step | Result (observed) |
|---|---|---|
| 03:49:50 | `apply -target=portainer_stack.watchtower_dm` | Recreated 03:49:51. Networks: `watchtower-internal` only. Binding `192.168.48.44:18080`. `ss` shows the listener on that address only |
| 03:50 | `curl` from the Mac, `wget` from prometheus-1 (ds-1) and prometheus-2 (NAS) | 200 `text/plain` with the token. 401 without the token |
| 03:50:28 | `apply -target=portainer_stack.prometheus` + redeploy | Healthy. Target `watchtower-dm` `http://192.168.48.44:18080/v1/metrics` up |
| 03:51:43 | `apply -target=portainer_stack.prometheus_2` + redeploy | Healthy. Same target up |
| 03:53:14 | `POST /v1/update` on `192.168.48.44:18080` | `Update session completed` scanned=3 skipped=1 updated=0 |

- The new dm log has `Published port detected - self-updates disabled`. Watchtower has `enable=false` on itself, so nothing changes.
- The keycloak-db work recreated `keycloak-db-0` on dm at 03:47:53Z. Watchtower did not.
- The plan after the apply shows only `alertmanager_1` and `freeswitch`. Both are drift from other work.
- 15-minute check at 04:08:02Z: on both replicas `min_over_time(up{job="watchtower"}[15m])` is 1 for both hosts.
  All 3 Watchtower rules are inactive with health ok. Alertmanager-1 holds no Watchtower alert.
  Rechecked at 06:13:50Z: still no Watchtower alert on either replica.
- Not checked live: the ds-2 shim `192.168.59.46/32` (hosts/README) and otel-collector `.46` (stacks.tf comment) look like the same kind of conflict.

## Not checked

- Whether the 04:00 and 04:30 MST scheduled runs work. Check `docker logs watchtower` after 11:30Z.

- Whether Alertmanager sent the WatchtowerScrapeDown notification (no access to the receivers).
