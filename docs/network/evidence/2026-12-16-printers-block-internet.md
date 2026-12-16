# Printers: ET-2800 scan and internet block (2026-12-16)

Collected 2026-12-16 19:05 UTC by an agent (pi, Claude) from the Mac on HOME.
Request: find the Epson ET-2800 MAC, check for a fixed IP, add a printers rule, and block printers from the internet.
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
- `192.168.0.75` is free. It has no reservation, no ARP entry, and is in no alias.
- HOME has no IPv6 address (`interfaces/opt2/ipaddrv6` is empty).
- `NET_Private_LANS` does not hold multicast or broadcast. A block to `!NET_Private_LANS` drops mDNS.
  The change uses a new destination alias with multicast and broadcast.

## Change (in the PR)

- `pfsense/dhcp-static-mappings.yml`: reserve `192.168.0.75` for `64:c6:d2:c5:87:81` (`EPSONC58781`).
- `pfsense/printers.yml` and `scripts/sync-pfsense-printers.py`: alias `DEV_Printers`, alias `NET_Printers_LocalDst`
  and floating quick block rule tracker `1795580201` on HOME, `DEV_Printers` to `!NET_Printers_LocalDst`, logged.

## Dry runs (2026-12-16, before merge)

```text
$ scripts/sync-pfsense-dhcp-static-mappings.py
  + CREATE opt2 64:c6:d2:c5:87:81 -> 192.168.0.75  (Epson ET-2800)
    pfSense accepts it (create, nothing written)

$ scripts/sync-pfsense-printers.py
alias DEV_Printers: add -> '192.168.0.33 192.168.0.39 192.168.0.75'
alias NET_Printers_LocalDst: add -> '10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 224.0.0.0/4 255.255.255.255/32'
floating rule 1795580201: add (Block printers from the internet (DEV_Printers))
```

## Unknowns

- Whether any computer prints to the ET-2800 by its old address `192.168.15.251`. A Bonjour (`dnssd://`) queue
  follows the move. A queue fixed to the IP does not.
- Whether the printers need any internet service. Epson Connect, HP ePrint and firmware updates stop working after
  the block. That is the intent of the request.
