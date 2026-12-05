# pfSense config changes, 2026-11-21 to 2026-12-05, and repo sync state

Collected 2026-12-05, 03:15 to 03:40 UTC. Read-only. Times below are pfSense local time (MST).

| File | Content |
| --- | --- |
| `01-revision-diffs.txt` | Each config revision in the window, diffed against the one before it (secrets removed) |
| `02-sync-plans.txt` | Plan output of every pfSense sync script from `origin/main` |

Coverage: `/cf/conf/backup` holds every revision from 2026-11-16 on, with no gaps. The last change is
2026-11-28 16:09. No other system was checked: NAS DSM, Omada, the switches and Proxmox keep no comparable history.

## Changes made in the GUI by `lamaral`

| When | Change | IaC path | State |
| --- | --- | --- | --- |
| 11-26 19:16 | "Edited a firewall alias": saved with no content change | none | nothing to sync |
| 11-26 19:17 | Enabled the HOME rule "pass from `GROUP_BasementPS45`" (tracker `1671165745`) | none | live only |
| 11-26 19:18 to 11-27 01:01 | UPnP: ACL changed 4 times, final: default deny, allow PS5 (.32, .38) and computer-andre (.49) | `pfsense/security.yml` | **accepted 2026-12-05**, copied to the repo |
| 11-26 19:47 | New rule on `opt6` (`ix0` parent, `carrier_ix0_10g`): block, IPv4+IPv6, any to any, no description | none | live only |
| 11-26 19:48 | Firmware branch 26.07 to 26.07.2, then the upgrade (from `192.168.32.59`, 22:16 to 22:20) | none | live only |
| 11-28 15:57 | Firewall/NAT advanced: states 3,218,000 to 2,097,152, table entries 400,000 to 524,288, frags 20,000 to 16,384, "bypass static routes" on | `pfsense/firewall-limits.yml` covers states only | **drift**: repo says 3,218,000 |
| 11-28 15:59 | Misc advanced: PHP memory limit 2048 MB | none | live only |
| 11-28 16:09 | System tunable `kern.ipc.nmbclusters = 1048576` | none | live only |

## Changes made by the system or by repo scripts

| When | Change | State |
| --- | --- | --- |
| 11-26 03:16 | ACME renewed `d.lcamaral.com` | normal |
| 11-26 16:33 | `sync-pfsense-syslog.py`: remote syslog to `192.168.32.50:514` | in sync |
| 11-26 21:04 | `sync-pfsense-firewall-limits.py`: states 3,218,000 | later changed in the GUI (above) |
| 11-26 22:16 to 22:20 | 26.07.2 upgrade reinstalled packages and **removed the RESTAPI package** | REST API gone |
| 11-26 23:53 | `sync-pfsense-security.py`: IOC block list, UPnP off | UPnP then turned back on in the GUI |

## Findings

1. The REST API package is not installed. The GUI login page answers `/api/v2`. Some scripts write
   through REST: `acme-actions`, `acme-certificates`, `host-overrides`, `cron-jobs`, `dhcp-options` and
   `outbound-nat`. Their apply does not work now. The plans of the first three fail as well.
2. miniupnpd is enabled but not running. It was not running on 2026-11-27 either. The cause is unknown.
3. Older drift, from before the window: the `ix0-watchdog.sh start` cron entry is missing live. The watchdog runs
   from its rc.d script. `ix0_link_metrics.sh` runs at `*/1` live and `*` in the repo, which is the same schedule.
   The DJI RC2 DHCP reservation has a description live and none in the repo.
