# Live pfSense state accepted into the repo (PR B)

Recorded 2026-12-05. Approval: `00-approval.md`. Plans before this PR: `02-apply-and-post-plans.txt`.

| Item | Repo change | Plan after the change |
| --- | --- | --- |
| PS5 rule on HOME (tracker `1671165745`), enabled | `pfsense/security.yml` `rules` | No changes |
| Block rule on `opt6` (tracker `1795747661`), kept as is | `pfsense/security.yml` `rules` | No changes |
| `ix0-watchdog.sh start` cron entry, missing live | removed from `pfsense/cron-jobs.yml` | No changes |
| `ix0_link_metrics.sh` cron minute `*/1` | `pfsense/cron-jobs.yml` | No changes |
| DJI RC2 DHCP description | `pfsense/dhcp-static-mappings.yml` | No changes |

## Drift found after the REST API came back, not changed

These were hidden while the REST API was down. Both are older than the two-week window and need their own decision.

- `sync-host-overrides.py`: the repo has `postfix-relay.d.lcamaral.com -> 192.168.59.14` (PR #113, 2026-11-11). It was
  never in the pfSense config. Clients that use pi-hole resolve it already.
- `sync-pfsense-acme-actions.py`: the `home.lcamaral.com` action `sync-certs-to-rproxy.sh` has status `enable` live
  and `active` in the repo. The other actions on that certificate use `enable` too.
