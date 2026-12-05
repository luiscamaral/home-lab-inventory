# NAS Download Station: settings, public IP and UPnP (2026-12-05)

Collected 2026-12-05 about 01:20 UTC. All checks were read-only. Nothing was changed.

| File | Source |
| --- | --- |
| `01-nas.txt` | `ssh nas`, without sudo |
| `02-pfsense.txt` | `ssh pfsense`, PHP config reads and `pfctl` |
| `03-repo-intent.txt` | `origin/main` and PR #204 |

Not checked:

- The Transmission `settings.json` file. Only root can read it, and sudo was not used.
- The Download Station task list.
- Reachability from the internet. No outside probe was run.

## Direct observations

1. Download Station runs Transmission and aMule. Transmission listens on TCP and UDP port 16891, and DHT
   uses UDP 6881. aMule uses TCP 4662 and UDP 4672 and 4665. (`01-nas.txt`)
2. Settings: encryption `always`, 30 peers for each torrent, upload limit 3500 KB/s, no download limit,
   at most 10 tasks. Download Station port mapping is off (`download_port_map_enabled="no"`). aMule is on,
   with UPnP off and encryption not required. (`01-nas.txt`)
3. The NAS sends internet traffic from `192.168.2.50` (`tnas`, `eth4.10`) through pfSense `192.168.4.1`.
   (`01-nas.txt`)
4. Every NAS address leaves the internet as `136.38.130.122`. That is the Google Fiber home address in
   Salt Lake City. The NAS has no VPN interface. pfSense has no policy route for the NAS.
   (`01-nas.txt`, `02-pfsense.txt`)
5. pfSense holds about 600 states for NAS P2P ports. All are outbound UDP from port 6881. pfSense changes the
   source port on every flow. No TCP state exists on port 16891. (`02-pfsense.txt`)
6. No pfSense port forward points at the NAS. (`02-pfsense.txt`)
7. The miniupnpd package is set to on (`enable=on`) for `lan`, `opt2`, `opt3` and `opt5`, with UPnP and
   NAT-PMP. Its allow list holds only three hosts: `192.168.0.32` and `192.168.0.38` (PS5)
   and `192.168.0.49` (computer-andre). Everything else is denied. The daemon is **not running**. (`02-pfsense.txt`)
8. PR #204 (merged 2026-11-27) set `upnp.enable: false` in `pfsense/security.yml` after the FreeSWITCH
   compromise. The GUI saved UPnP settings at 2026-11-27 01:01 MST, after that apply. (`02-pfsense.txt`,
   `03-repo-intent.txt`)
9. The NAS has no global IPv6 address. (`01-nas.txt`)
10. `docs/network/pfsense.md` says WAN1 sits behind an ISP router. Live, `igc0` holds the public address
    itself. The doc is out of date. (`02-pfsense.txt`)

## Conclusions

- **Not anonymous.** Trackers, DHT nodes and peers see the home address `136.38.130.122`.
- **Not reachable from outside.** No port forward exists and UPnP is not running. The NAS is also not on
  the UPnP allow list. The NAS can only connect to peers that accept incoming connections. That is the main
  speed limit.
- **Live config drifts from the repo.** The repo says UPnP off, and the live config says on. The daemon does
  not run, so the effect is the same for now.

## Unknowns

- Why miniupnpd does not start. The process was also down on 2026-11-27 (see the PR #204 evidence).
- Which port Transmission really uses. Download Station rewrites `settings.json`, which needs root to read.
