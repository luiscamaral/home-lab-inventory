# Home Network sheet review, 2026-11-28

## Scope

The user asked to compare the Google Sheet "Home Network 2022" with this repo and the live network,
then update every tab.

- Sheet read: 2026-11-28 19:52 MST, through the user's Firefox session.
  Each tab was exported as CSV. A full XLSX export was kept as a backup.
- Live reads: 2026-11-29 02:52 to 02:55 UTC. All of them were read-only. No setting changed.

| Source | Method | What was read |
| --- | --- | --- |
| pfSense | `ssh pfsense` | `ifconfig` for igc0, igc1, igc3 and the ix0 VLANs, `arp -an`, a ping sweep of `192.168.32.33-62`, the DHCP lease file, and `config.xml` (interfaces, DHCP ranges, static maps, aliases, gateways, VIPs) through `php -r` reads |
| Omada controller `192.168.32.40` | API v2, GET calls after login | Site, devices, LAN networks, and switch24a port profiles and link state |
| switch24a | SNMP v2c, read-only | `ifAlias`, `ifOperStatus`, `ifHighSpeed` |
| Repo | files | `docs/network/pfsense.md`, `docs/network/switch24a/`, `inventory/*.md`, `pfsense/*.yml`, recent evidence |

Credentials came from Vault and the Keychain. None are in this file. The WAN1 public address is left out on purpose.

Not checked: the UniFi controller and the Wi-Fi AP settings, Proxmox bridge-to-port mapping by LLDP,
the WAN2 provider name, and the physical cables and labels.

## Direct observations

### Networks

| Item | Sheet (2022) | Live (2026-11-29) |
| --- | --- | --- |
| ADMIN | 192.168.32.32/27, VLAN 1, IPv6 `fd10:10:10:a1::/64` | `igc3` 192.168.32.33/27, no IPv6 |
| HOME | VLAN 10, 192.168.0.0/20 | `ix0.10` 192.168.4.1/20, pool .15.240-.254, 208 reservations |
| Servers | VLAN 28, 192.168.48.0/20 | `ix0.28` 192.168.48.1/20, pool .63.192-.199, 8 reservations |
| Guest | VLAN 105, 192.168.128.0/26 | `ix0.105` 192.168.128.1/**24**, pool .51-.61, 3 reservations |
| IoT | VLAN 205, `fd10:10:10:a5::/64` | `ix0.205` 192.168.16.1/24 plus `fc00:1cd::1/64`, pool .150-.254, 36 reservations |
| WAN1 | VLAN 21, 192.168.28.0/24 behind the GFiber modem | `igc0` has a public IPv4 from DHCP. Default route on `igc0` |
| WAN2 | VLAN 22, Verizon, 192.168.29.0/24 | `igc1` 192.168.12.2 and 192.168.12.32 (/24) |
| Pfsense1/2 and a VIP | .33 VIP, .34, .35 | No VIP configured. One pfSense on .33 |

Omada networks: Default (1), Home (10), Servers (28), GuestWifi (105), IoT (205), None (4094).
VLANs 21 and 22 are not defined in Omada.

### ADMIN hosts

- Answered ping: .33, .39, .40, .41, .43, .44, .45, .50, .57.
- ARP entry, no ping reply: .61 and .62 (same MAC `ac:16:2d:8d:ba:8c`, Proxmox).
- No reply: .34-.38, .60.
- `192.168.32.41` answers with MAC `5a:38:0f:4b:70:2f`. Its reservation is for `5a:38:0f:4b:70:2e`.
- `192.168.32.57` is a DHCP lease, hostname `ilod89d675f04cc`. The repo host override `ilo` points to `.36`.
- The reservation `xoa-srv` (`.38`) still exists. Nothing answers there.

### switch24a

- Omada: model SG3428X, firmware 1.30.24 Build 20260509, site `LAHome`, uptime 1 day 23 h.
- All port names are `Port1` to `Port28`. The 2026-06-18 config had descriptions such as `Synology-LAG` and `Firewall`.
- Link up at 1G: 2, 4, 6, 8 (LAG2), 10, 12, 14, 16, 23. Link up at 10G: 25 to 28. The other ports are down.

| Profile | Ports |
| --- | --- |
| `Trunk-v2` | 1, 25, 27, 28 |
| `AP-105-205-v2` | 3, 5, 7 |
| `NAS-LAG` | 4, 6, 8 |
| `Xen1-v2` | 12 |
| `HomeOffice-v2` | 26 |
| `Access-v10` | 2, 14, 24 |
| `Default` | 10, 16, 22, 23 |
| `Isolation-4094` | all other ports |

### pfSense aliases (cleanup candidates)

- `USER_Davi` contains `192.168.87`, which is not a valid host address.
- `NET_LocalNetworks` lists GUEST as `192.168.128.0/26`. The interface is /24.
- `IoT_DHCP` is `192.168.16.224/27`. The DHCP pool is `.150-.254`.

### DHCP reservations

- Two IPs each hold two reservations: `192.168.2.12` and `192.168.4.77`.
- Many HOME reservations carry names of retired systems (XenServer, XOA, Talos, k3s, Jenkins, GitLab).
- The 2022 IoT block plan is not followed. Wyze cameras sit in the "Amazon" block, and Tasmota devices sit in the "Google" block.
  The "Others" block (.160/27) is inside the DHCP pool.

## Changes made

- The sheet was backed up first: `My Drive/Home Network 2022 - backup before 2026-11-28 update.xlsx`.
  Version history also keeps the old version.
- A new workbook was built from the reads above, with the tabs README, Networks & VLANs, switch24a and Issues.
  It was put in My Drive as `zz-tmp Home Network update 2026-11-28.xlsx` so it can be imported into the original sheet.
- No network device, IaC file or pfSense setting was changed.

## Not established

- Which Proxmox NIC is on switch ports 10 and 12. The sheet says "verify".
- The WAN2 provider.
- Whether the four 2022 issues (DNS redirect, SSDP, Google devices) still happen.
