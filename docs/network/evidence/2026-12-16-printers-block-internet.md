# Printers: ET-2800 scan and internet block (2026-12-16)

Collected 2026-12-16 19:05 UTC by an agent (pi, Claude) from the Mac on HOME.
Request 1: find the Epson ET-2800 MAC, check for a fixed IP, add a printers rule, and block printers from the internet.
Nothing was changed while this evidence was collected. All reads were read-only.

## Sources checked

- pfSense: `arp -an`, `/var/dhcpd/var/db/dhcpd.leases`, `/cf/conf/config.xml` (read through `config_get_path`)
- The printer: IPP `get-printer-attributes` on `ipp://192.168.15.251:631/ipp/print`, and Bonjour (`dns-sd`)
- Not checked: the Omada controller and the switch port of the printer, and the printer web UI

## Direct observations

### ET-2800 identity

Bonjour on HOME listed `EPSON ET-2800 Series` at `EPSONC58781.local.:631`.

```text
$ ipptool -tv ipp://192.168.15.251:631/ipp/print get-printer-attributes.test
printer-make-and-model = EPSON ET-2800 Series
printer-uuid = urn:uuid:cfe92100-67c4-11d4-a45f-64c6d2c58781
```

pfSense ARP:

```text
? (192.168.15.251) at 64:c6:d2:c5:87:81 on ix0.10 expires in 1175 seconds [vlan]
```

The MAC `64:c6:d2:c5:87:81` matches the last 6 hex digits of the printer UUID and of the name `EPSONC58781`.

### Fixed IP

The printer has **no** fixed IP:

- `grep -c 64:c6:d2:c5:87:81 /cf/conf/config.xml` returned `0`. There is no static mapping.
- All 5 leases for that MAC in `dhcpd.leases` are `192.168.15.251`. That address is in the HOME dynamic pool
  (`NET_Home_DHCPRange` = `192.168.15.240/28`). The lease time is 20 minutes.
- The printer does not answer ICMP. TCP 80 and 631 are open.

### Internet access today

HOME (`opt2`) rules that pass printer traffic to any destination, in order:

| Index | Tracker | Rule | Matches |
| --- | --- | --- | --- |
| 12 | 1783459652 | SCAV: P2P ports any-host to scavenger | all printers, P2P ports only |
| 61 | 1670910029 | Allow DHCP Range (`NET_Home_DHCPRange` to any) | ET-2800 |
| 66 | 1671257218 | `USER_Livia` to any | XP-830 (`.0.33`), HP 7740 (`.0.39`) |

No rule blocked printers from the internet.

### Other facts used in the design

- The other printers already hold reservations: XP-830 `9c:ae:d3:81:fa:9e` at `192.168.0.33` and
  HP OfficeJet Pro 7740 `b0:5c:da:bb:14:9d` at `192.168.0.39`.
- `192.168.0.75` is free. It has no reservation, no ARP entry, and is in no alias. It was the first choice
  for the ET-2800. Request 2 replaced it with the printer range below.
- HOME has no IPv6 address (`interfaces/opt2/ipaddrv6` is empty).
- `NET_Private_LANS` does not hold multicast or broadcast. A block to `!NET_Private_LANS` drops mDNS.
  The change uses a new destination alias with multicast and broadcast.

## Printer survey and range (2026-12-16 19:21-19:40 UTC)

Request 2: reserve a range of 5 addresses for printers, cover it with the rule, and move the printers into it.

### Printers found

Sources:

- Bonjour browse on HOME (`_ipp`, `_ipps`, `_printer`, `_pdl-datastream`, `_uscan`, `_scanner`)
- pfSense reservations and leases on every scope (vendor and "printer" names)
- a TCP check of 515, 631 and 9100 on all 218 IPv4 hosts in the pfSense ARP table

`nmap` from the Mac reported every port as filtered. `nc` opened the same ports. So the check used `nc`.

| Device | MAC | Address before | Evidence |
| --- | --- | --- | --- |
| Epson XP-830 | `9c:ae:d3:81:fa:9e` | `192.168.0.33` (reserved) | Bonjour, 515/631/9100 open |
| HP OfficeJet Pro 7740 | `b0:5c:da:bb:14:9d` | `192.168.0.39` (reserved) | Bonjour, 515/631/9100 open |
| Epson ET-2800 | `64:c6:d2:c5:87:81` | `192.168.15.251` (dynamic) | Bonjour, 515/631/9100 open |

All three take their address from DHCP. `/var/log/dhcpd.log` shows `DHCPACK on 192.168.0.33` and
`DHCPACK on 192.168.0.39` at 12:13 local time. So a reservation change reaches them at the next renewal.

Hosts with only 9100 open were checked with `GET /metrics`. All of them are Prometheus exporters, not printers:
`.0.16`, `.0.50`, `.1.50`, `.2.50`, `.7.10`, `.7.11`, `.32.50`, `.48.44-46`, `.4.1` (node exporter),
`.1.43`, `.1.44` (Wi-Fi probe). `.1.42` gave no metrics. It is reservation `HO-WIFI-PROBE` (ESP32-C5).

Also reserved, and **not** in this change: two 3D printers, `elegoo-neptune4max` (`192.168.0.25`) and
`bambulab-a1` (`192.168.0.53`, which is also in the `USER_Gabriel` alias).

### Range choice

`192.168.0.90`-`.99` has no reservation, no ARP entry, and no match in `config.xml` (aliases, rules,
overrides). The repo has no match either. The range is `192.168.0.90`-`.94`.
`.85`, `.87`-`.89`, `.100`-`.102`, `.108` and `.110` appear in `config.xml` and were skipped.

### Things that depend on the old addresses

- This Mac's CUPS queues `EPSON_XP_830_Series` (`ipps://192.168.0.33:631/ipp/print`) and
  `HP_OfficeJet_Pro_7740_series__Livia_Atelier_` (`ipps://192.168.0.39:631/ipp/print`) use the IP.
  They break after the move until updated. `EPSON_ET_2800_Series` and the XP-830 fax queue use `dnssd://`.
- pfSense alias `USER_Livia` (not managed by this repo) lists `192.168.0.33` and `192.168.0.39`.
  After the move those entries point at free addresses.
- Other computers were not checked. Any queue fixed to an old IP breaks too.

## Change (in the PR)

- `pfsense/dhcp-static-mappings.yml`: XP-830 `.33` to `.90`, HP 7740 `.39` to `.91`, new reservation
  ET-2800 `.92`.
- `pfsense/printers.yml` and `scripts/sync-pfsense-printers.py`: alias `DEV_Printers` covers the whole range
  `192.168.0.90`-`.94` (2 spare slots). Alias `NET_Printers_LocalDst`. Floating quick block rule tracker
  `1795580201` on HOME, `DEV_Printers` to `!NET_Printers_LocalDst`, logged.

## Dry runs (2026-12-16 19:40 UTC, before merge)

```text
$ scripts/sync-pfsense-dhcp-static-mappings.py
  ~ UPDATE opt2 9c:ae:d3:81:fa:9e -> 192.168.0.90   (pfSense accepts it)
  ~ UPDATE opt2 b0:5c:da:bb:14:9d -> 192.168.0.91   (pfSense accepts it)
  + CREATE opt2 64:c6:d2:c5:87:81 -> 192.168.0.92  (pfSense accepts it)

$ scripts/sync-pfsense-printers.py
alias DEV_Printers: add -> '192.168.0.90 192.168.0.91 192.168.0.92 192.168.0.93 192.168.0.94'
alias NET_Printers_LocalDst: add -> '10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 224.0.0.0/4 255.255.255.255/32'
floating rule 1795580201: add (Block printers from the internet (DEV_Printers))
```

## Unknowns

- Whether any computer prints to the ET-2800 by its old address `192.168.15.251`. A Bonjour (`dnssd://`) queue
  follows the move. A queue fixed to the IP does not.
  The same holds for the XP-830 and HP queues listed above.
- Whether the printers need any internet service. Epson Connect, HP ePrint and firmware updates stop working after
  the block. That is the intent of the request.
