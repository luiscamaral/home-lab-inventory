# 🔥 pfSense — Main Router & Gateway

Primary firewall, router, DNS resolver, dual-WAN gateway, HAProxy edge, and ACME
certificate authority for the homelab. Every VLAN in the house routes through
this box, and it issues the wildcard certs that Nginx-rproxy on dockermaster
serves.

## Identity

| Field | Value |
| --- | --- |
| Hostname | `pfsense.admin.lcamaral.com` |
| Short name | `pfsense` |
| Role | Main router, firewall, DNS, DHCP, ACME, HAProxy edge |
| Access | `ssh pfsense` (key-based, no password / username needed, port **3220**) |
| Version | pfSense Plus **26.07.2-RELEASE** (upgraded 2026-11-26, kernel built 2026-11-19) |
| Kernel | FreeBSD 16.0-CURRENT (`plus-RELENG_26_07_2-n256643`) |
| Architecture | amd64 |
| Web GUI | `https://pfsense.home.lcamaral.com` (HAProxy TLS on 443 → GUI over **plain HTTP** on `127.0.0.1:56880`). Break-glass (bypasses HAProxy): `http://192.168.4.1:56880` |
| REST API | `https://pfsense.home.lcamaral.com/api/v2` — see `docs/network/pfsense-api.md` |

## Hardware

| Field | Value |
| --- | --- |
| Vendor OUI | `a8:b8:e0` → **Netgate** |
| CPU | Intel Core **i3-N305** (8 cores, Alder Lake-N) |
| RAM | 16 GB |
| Storage | ZFS pool `pfSense`, 408 GB usable |
| Boot environments | 10 BEs. Default: `quick-20260411175824_20261126194844` (26.07.2). Copy: `good-20270101-dec31-config`. See [Boot environments](#boot-environments) |
| NICs | 2× 10GbE SFP+ (`ix0`, `ix1`) + 4× 2.5GbE (`igc0`–`igc3`) |

> **Likely model**: Netgate 8200 (i3-N305 + 2× 10GbE SFP+ + 4× 2.5GbE is that
> appliance's exact fingerprint). Unconfirmed in config — update when verified.

## Physical Interface Map

| FreeBSD if | Speed | Role | IPv4 | Link | Notes |
| --- | --- | --- | --- | --- | --- |
| `ix0` | 10G SFP+ | **LAN trunk** | — | 10Gbase-SR, active | Parent of all VLANs |
| `ix1` | 10G SFP+ | — | — | no carrier | Spare |
| `igc0` | 2.5G | **WAN1** | `192.168.28.3/24` | active | Google Fiber (behind ISP router `192.168.28.1`) |
| `igc1` | 2.5G | **WAN2** | `192.168.12.2` + `192.168.12.32/24` | active (1GbE) | Backup WAN — two IPs, see note below |
| `igc2` | 2.5G | — | — | no carrier | Spare |
| `igc3` | 2.5G | **ADMIN** | `192.168.32.33/27` | active | Management subnet |

> **WAN2 dual-IP**: `igc1` carries both `192.168.12.2` and `192.168.12.32` in
> the same /24. Config labels it `WAN2_DHCP` but pfSense is pinning both — this
> is either a DHCP-assigned + static override or a CARP / VIP setup. Worth
> confirming before relying on failover.

## VLAN Map (all on `ix0` trunk)

| VLAN | ifname | Name | Subnet | Gateway | Purpose |
| --- | --- | --- | --- | --- | --- |
| 10 | `ix0.10` | **HOME** | `192.168.0.0/20` | `192.168.4.1` | Main LAN — hosts, laptops, phones, printers |
| 28 | `ix0.28` | **SRVAN** | `192.168.48.0/20` | `192.168.48.1` | Server VLAN — Docker macvlan `Docker-servers-net` lives here |
| 105 | `ix0.105` | **GUEST** | `192.168.128.0/24` | `192.168.128.1` | Isolated guest Wi-Fi |
| 205 | `ix0.205` | **IoT** | `192.168.16.0/24` + ULA `fc00:1cd::/64` | `192.168.16.1` / `fc00:1cd::1` | IoT devices — only VLAN with IPv6 |

### Cross-references

- Docker `Docker-servers-net` macvlan = SRVAN VLAN 28, container range
  `192.168.59.0/26` is carved out of the /20 for static macvlan assignments.
- Proxmox bridges `vmbr10`/`vmbr28`/`vmbr205` map to HOME / SRVAN / IoT.
- Management subnet `192.168.32.32/27` (ADMIN) is where Proxmox
  (`192.168.32.61`), dockermaster management, and pfSense itself live.

## Routing & Dual-WAN Failover

**Default route**: `192.168.28.1` via WAN1 (`igc0`)

### Static routes

| Destination | Via | Interface |
| --- | --- | --- |
| `8.8.0.0/16` + `8.8.8.8` | `192.168.28.1` | WAN1 — keeps DNS monitoring bound to WAN1 |
| `192.168.100.0/24` | `192.168.7.10` | `ix0.10` (HOME) — routes through Proxmox to an inner lab net |

**Gateway group**: `WAN1 GoogleFiber Preferred`

| Tier | Member | Trigger |
| --- | --- | --- |
| 1 | `WAN1GW` (Google Fiber) | `downloss` — fail over on packet loss OR link down |
| 2 | `WAN2_DHCP` (backup ISP) | |

## DNS

- **Resolver**: Unbound (`/usr/local/sbin/unbound`), running on **all VLAN
  gateways**:

  | Interface | DNS (53) | DoT (853) | Control (953) |
  | --- | --- | --- | --- |
  | `127.0.0.1` (localhost) | yes | yes | yes |
  | `192.168.32.33` (ADMIN) | yes | yes | — |
  | `192.168.4.1` (HOME) | yes | yes | — |
  | `192.168.48.1` (SRVAN) | yes | yes | — |
  | `192.168.128.1` (GUEST) | yes | yes | — |
  | `192.168.16.1` (IoT) | yes | yes | — |

- **DoT certificate**: ACME `pfsense` (`*.home.lcamaral.com`, Let's Encrypt), set
  2026-11-10 (Services → DNS Resolver → SSL/TLS Certificate). It was the
  self-signed "GUI default" before, which expired on 2026-10-07. Clients must use
  a `*.home.lcamaral.com` name (e.g. `pfsense.home.lcamaral.com`) as the TLS
  server name. Unbound reads the cert only at start, so the ACME `pfsense` cert
  restarts it after every renewal (`pfsense/acme-actions.yml`, PR #89).

- **DHCP → DNS integration**: `dhcpleases` daemon writes leases into
  `/var/unbound/dhcpleases_entries.conf` so DHCP clients are resolvable by
  hostname immediately.
- **Primary LAN domain**: `home.lcamaral.com`
- **Management domain**: `admin.lcamaral.com` (pfSense, Proxmox mgmt, etc.)
- **DHCP server**: ISC `dhcpd` on UDP/67 (not Kea) — lease database at
  `/var/dhcpd/var/db/dhcpd.leases`.

## DynDNS (DreamHost)

pfSense updates DreamHost DNS records with current WAN IPs:

| Hostname | Source |
| --- | --- |
| `homelab.lcamaral.com` | WAN1 |
| `wan1.home.lcamaral.com` | WAN1 |
| `wan2.home.lcamaral.com` | WAN2 |
| `hbbs.home.lcamaral.com` | WAN1 — RustDesk signal server |
| `hbbr.home.lcamaral.com` | WAN1 — RustDesk relay server |

Current WAN IPs: check `/conf/dyndns_*.cache` or query the REST API.

## Certificates (ACME / LetsEncrypt)

pfSense runs the **ACME package** and is the authoritative issuer for the
homelab wildcard certs. Certs live under `/conf/acme/`:

| Cert name | Subject (CN) | Expires | Files | Used by |
| --- | --- | --- | --- | --- |
| `d.lcamaral.com` | `*.d.lcamaral.com` | **2027-01-26** | `.crt` `.key` `.fullchain` `.ca` `.all.pem` | Nginx-rproxy on all 3 Docker hosts (pushed by `/root/sync-certs-to-rproxy.sh`) |
| `home.lcamaral.com` | `home.lcamaral.com`, `*.home.lcamaral.com` | **2027-01-09** | same set | HAProxy shared-frontend (first crt-list entry), rproxies |
| `pfsense` (refid `6647fa1969bcc`) | `*.home.lcamaral.com` | **2027-01-05** | same set | HAProxy shared-frontend, **Unbound DoT**, webgui `ssl-certref` (unused while the GUI is HTTP), pfnet-controller |

Expiry dates as of 2026-11-10. ACME renews them automatically, so treat the
dates as a snapshot.

**Renewal hooks** (ACME actions):

- `home.lcamaral.com`: `rc.restart_webgui`, `haproxy.sh restart`,
  `sync-certs-to-rproxy.sh home.lcamaral.com`
- `pfsense`: `rc.restart_webgui`, `haproxy.sh restart`, `pfSsh.php playback svc
  restart unbound`
- `d.lcamaral.com`: `sync-certs-to-rproxy.sh d.lcamaral.com`

The repo-claimed hooks are in `pfsense/acme-actions.yml`. Sync them with
`scripts/sync-pfsense-acme-actions.py [--cert NAME]`.

**Non-ACME certificate entries** (cleanup candidates):

- `GUI default` (refid `6647cf496e621`): self-signed, **expired 2026-10-07**.
  It was re-saved twice in the GUI on 2026-11-10 and is still expired. Its only
  remaining reference is HAProxy frontend `http-to-https` `ssloffloadcert`
  (port 80, no TLS, cosmetic). Repoint that field to `pfsense`, then delete it.
- `hubitat` (refid `6647fdb48c692`): a lone private key, no certificate, not
  referenced anywhere. Safe to delete.

> **Integration note**: `terraform/portainer/stacks.tf` says _"All services
> route through Nginx — certs managed by pfSense"_. This is the box it's
> talking about. Any cert rotation happens here.

## HAProxy

Installed as a pfSense package. Config at `/var/etc/haproxy/haproxy.cfg`.

**Bind listeners** (from `sockstat`):

| Address | Port | Purpose |
| --- | --- | --- |
| `127.0.0.1` | 2200 | `localstats` — local HAProxy stats socket |
| `192.168.4.1` (HOME) | 80, 443 | LAN edge — HTTP-to-HTTPS redirect + TLS frontend |
| `192.168.48.1` (SRVAN) | 443 | Server VLAN TLS frontend |
| `192.168.32.33` (ADMIN) | 80 | Management redirect |

**Frontends**: `shared-frontend` (multi-SNI), `http-to-https` (redirect)
**Backends**: `pfsense.local_ipvANY` (WebGUI passthrough via ACL
`pfsense1acl`), others TBD

**WebGUI backend contract**: `server pfsense-local 127.0.0.1:56880 check`, with
**no `ssl`**. HAProxy terminates TLS and health-checks the GUI over plain HTTP,
so **System → Advanced → Admin Access must stay protocol HTTP, port 56880**.
On 2026-11-10 (22:41→22:47) it was set to HTTPS. The health check got 400
(`127.0.0.1 "GET / HTTP/1.0" 400` every 5 s in `/var/log/nginx.log`), the backend
went DOWN, and 443 and the REST API returned 503. Restarting the GUI does not
fix this; saving the protocol back to HTTP does. Check the backend with
`echo "show stat" | socat stdio /tmp/haproxy.socket | grep pfsense-local`. For
end-to-end TLS, enable SSL on the backend server in the same change.

## pfBlockerNG

**Not installed** (verified 2026-11-10): no package, no `installedpackages/pfblockerng`
config, no `/var/db/pfblockerng/`, no pfB rule labels. When and why it was removed
is not recorded.

## Installed Packages

As of 2026-11-10 (`pkg info | grep pfSense-pkg-`): `Avahi` 2.2_10, `Cron` 0.3.8_8,
`LADVD` 1.2.2_7 (LLDP/CDP), `Nexus` 26.07_3 (Netgate), `RESTAPI` **2.10_2**,
`Service_Watchdog` 1.8.7_7, `Shellcmd` 1.0.7, `acme` 1.3.2, `bandwidthd` 0.7.11,
`frr` 2.1.3_2, `haproxy` 0.65.7, `iperf` 3.0.6, `nmap` 1.4.4_12, `node_exporter`
0.18.1_8, `sudo` 0.3.4.

`RESTAPI` is third-party and every pfSense upgrade removes it. It was missing
from 2026-09-12 to 2026-11-10, and again from 2026-11-26 (26.07.2 upgrade). The pinned build is in
`pfsense/restapi.yml`. Install it with `scripts/sync-pfsense-restapi.py --apply`. See "After a pfSense upgrade"
below. Installing it also adds two
hourly cron jobs (`manage.php refreshcache RESTAPIVersionReleasesCache` /
`AvailablePackageCache`). `pfsense/cron-jobs.yml` intentionally leaves those
package-managed jobs alone.

## Exposed Services (from `sockstat -4l`)

| Service | Listen | Notes |
| --- | --- | --- |
| `sshd` | `*:3220` | **Non-standard SSH port** — key-based auth, root shell |
| Web GUI (Nginx) | `*:56880` | Non-standard port |
| `node_exporter` | `192.168.4.1:9100` | **Prometheus scrape target** — running and healthy |
| Unbound DNS | all VLAN gateways `:53` | DNS resolver for all VLANs |
| Unbound DoT | all VLAN gateways `:853` | DNS-over-TLS on all VLANs |
| Unbound control | `127.0.0.1:953` | Unbound control channel |
| `ntpd` | all interfaces `:123` | NTP server for LAN |
| ISC `dhcpd` | `*:67` | DHCP |
| `syslogd` | `*:514` | Remote syslog receiver |
| `avahi-daemon` | `*:5353` | mDNS |
| `miniupnpd` | `*:1900/2189` | UPnP IGD and NAT-PMP, default deny, 3 hosts allowed (`pfsense/security.yml`). Enabled but not running on 2026-12-05 |
| HAProxy | see above | LAN TLS edge |

## Integration Points

- **Prometheus (dockermaster)**: scrapes pfSense via `node_exporter` at
  `192.168.4.1:9100` (running and healthy), plus SNMP.
- **Nginx-rproxy (dockermaster)**: consumes the `d.lcamaral.com` wildcard cert
  issued by the ACME package here.
- **Cloudflare tunnel (`bologna`)**: lives in front of Nginx-rproxy, not
  pfSense — pfSense only sees return traffic for `*.cf.lcamaral.com`.
- **DreamHost DNS**: updated by the DynDNS client for WAN tracking hostnames.
- **Proxmox**: uses pfSense as default gateway on the HOME/SRVAN/IoT bridges.

## REST API

pfSense runs `pfSense-pkg-RESTAPI` at the version pinned in `pfsense/restapi.yml` — 200+ endpoints for full CRUD on
firewall, routing, DNS, DHCP, HAProxy, ACME, certs, and system config.

- **Base URL**: `https://pfsense.home.lcamaral.com/api/v2`
- **Auth**: `X-API-Key` header — token from macOS Keychain (`pfsense-api-token`)
- **GraphQL**: also available at `/api/v2/graphql`
- **Full reference**: see `docs/network/pfsense-api.md`

```bash
TOKEN=$(security find-generic-password -a ${USER} -s pfsense-api-token -w)
curl -sk -H "X-API-Key: $TOKEN" https://pfsense.home.lcamaral.com/api/v2/status/system
```

## Operational Notes

- **Config backups**: `/cf/conf/config.xml` plus `config.xml.bak.*` timestamped
  copies, kept by the system inside each BE. Vault does **not** back these up today.
  Off-box copies (mode 600, secrets inside): `~/shared/80.Backups/pfsense/`.
- **SSH auth**: key-based on non-standard port **3220**, no username prompt
  (`ssh pfsense` just works via ~/.SSH/config). There is no password. Do not
  change this without coordinating with the management-workstation keys.
- **Sudo package** is installed, so non-root command execution is possible if
  later needed for an automation account.
- **`Service_Watchdog`** restarts crashed services automatically — if HAProxy
  dies it should come back within ~1 min.
- **`Shellcmd`** package runs `service node_exporter onestart` at boot — this is
  how node_exporter gets started (it's not a standard pfSense service).

## Boot environments

pfSense keeps `/` **and `/cf`** (so `config.xml` and `/conf/acme` certs) inside each boot environment (BE).
Booting an older BE brings back its older config and older certificates. `/var` and `/var/log` are shared.

- List: `bectl list`. `N` = running now, `R` = default at next boot, `T` = next boot only.
- Inspect another BE safely: `mkdir /tmp/be && bectl mount <BE> /tmp/be`, read, then `bectl umount <BE>`.
- **Never** run `zfs mount` (least of all `-O`) on `pfSense/ROOT/*`. Their mountpoint is `/`, so it lays an
  old root over the live one. On 2027-01-01 this stopped SSH and the web GUI until a reboot.
- Boot another BE once: `bectl activate -t <BE>`, then reboot. Make it the default: `bectl activate <BE>`.
- After booting a BE, check `/etc/version`, the `config.xml` date and `openssl x509 -enddate` on `/conf/acme/*.crt`.

Incident 2027-01-01: after a power supply failure the box came up in the September BE (26.03.1, config of
2026-09-12, expired certs). Fixed by booting the December BE and making it the default.
Evidence: `docs/evidence/2027-01-01-pfsense-wrong-boot-environment.md`.

## After a pfSense upgrade

Do these in order. Each pin change is a PR, merged before any apply.

1. Record the new version here (Identity table) and in `pfsense/restapi.yml` (`pfsense_version`).
2. Pick the REST API build for that version from the pfrest releases page. Update `release`, `pkg_version`,
   `asset` and `sha256` in `pfsense/restapi.yml`. Merge, then run `scripts/sync-pfsense-restapi.py --apply`
   from `main`. It restores only the REST API settings and keys, and stops if anything else changed.
3. Run every `scripts/sync-pfsense-*.py` in plan mode. All should print "No changes", apart from known drift.
4. Check that UPnP and HAProxy run.

## Change log

- **2027-01-01**: NordVPN dropped (subscription cancelled). PR #230 was never applied: no WireGuard
  package, tunnel or rules existed on pfSense. Source, script and guide removed.

- **2027-01-01**: booted the wrong BE after a power failure (see [Boot environments](#boot-environments)).
  Default BE set back to the December one. New BE `good-20270101-dec31-config`. Config copy in
  `~/shared/80.Backups/pfsense/` (not in git).

- **2026-11-26 to 2026-11-28** (from the config history, see `docs/network/evidence/2026-12-05-pfsense-config-scan/`):
  - Upgrade to 26.07.2. It removed the RESTAPI package.
  - GUI changes, all accepted into IaC on 2026-12-05: UPnP ACL, firewall limits, PHP memory limit,
    `kern.ipc.nmbclusters`, the PS5 rule on HOME and a block rule on `opt6`.

- **2026-11-10**:
  - Admin Access was briefly set to HTTPS (22:41), causing a 503 on 443, and
    reverted to HTTP (22:47). The webgui `ssl-certref` stays on ACME `pfsense`.
  - The "GUI default" cert was re-saved twice; it is still expired.
  - DNS Resolver DoT cert switched to ACME `pfsense` (22:59).
  - RESTAPI 2.10_2 reinstalled (23:01; this added 2 package cron jobs).
  - ACME `pfsense` gained an `unbound` restart hook (23:10, PR #89).
  - All of the above came from pfSense's config history (`/conf/backup/`).

## Known Gaps / Things To Verify

1. **Hardware model** — confirm Netgate 8200 vs. 6100 Max vs. custom build.
2. **WAN2 dual-IP on `igc1`** — clarify whether `192.168.12.2` is a CARP VIP,
   alias, or manual override on top of DHCP.
3. **`192.168.100.0/24` route** — what lives behind Proxmox at that subnet?
4. **Firewall rule inventory** — not captured here; `/tmp/rules.debug` has the
   full compiled ruleset if a full audit is needed.
5. **Config.XML snapshot** — not stored in this repo. Decide whether to push
   periodic redacted exports into `backups/` or into Vault.
6. **IPv6** — only IoT VLAN has ULA. No public IPv6 delegation from either WAN.
7. **ix0 watchdog runs unmerged code** (found 2026-11-10): the live
   `/usr/local/sbin/ix0-watchdog.sh` matches branch `fix/ix0-watchdog-safety`,
   not `main`. `sync-pfsense-scripts.py --apply` from `main` would roll it back.
   The cron dry-run also differs: the live `ix0_link_metrics.sh` cron `minute`
   field doesn't match the YAML, and the `ix0-watchdog.sh start` cron declared on
   `main` is not live. Reconcile by merging that branch, not by syncing `main`.
8. **`WAN1GW` gateway name**: two WAN filter rules use gateway `WAN1GW`, but the
   gateway is named `WAN1_DHCP`. Filter reloads log "The gateway: WAN1GW is
   invalid or unknown" and ignore the gateway on those rules.
