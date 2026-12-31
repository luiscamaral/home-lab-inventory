# "bad name in dhcpd.leases" errors, 2026-12-31 04:16–04:20 MST

Question: did any change made in this session on pfSense cause these errors?

## Answer: no. Read-only checks on pfSense, 04:16–04:20 MST

- No config change from this session. `config.xml` revision list: one entry, 2026-12-31 04:13,
  `lamaral@127.0.0.1[192.168.0.7] (Local Database): Services: ACME: General Settings saved.` (not this agent).
- Config backups: newest 2026-12-31 04:13 (same ACME save). None around 2026-12-29 when this
  session ran checks.
- All commands this session on pfSense were reads (`pfctl -s/-ss`, `dnctl show`, `netstat`,
  `ifconfig`, `arp`, `ping`, `curl`, `php -r config_get_path`, `grep`). The only write was
  `/tmp/dn.sh` (scp, later removed).
- `dhcpd` pid 73107 started 2026-12-25 11:13:47. `dhcpleases` pid 75723 started 2026-12-27
  07:50:29. Both before this session.

## What the error is (direct observation)

- `dhcpleases` parses `/var/dhcpd/var/db/dhcpd.leases` after every lease write and logs
  `bad name in /var/dhcpd/var/db/dhcpd.leases` once per lease with a hostname pfSense rejects.
  It still sends `Sending HUP signal to dns daemon`, so DNS updates continue.
- Invalid client-hostnames in the live leases file:

| IP | client-hostname | Bad char |
|---|---|---|
| 192.168.128.55 | `Andre's room TV` | space, apostrophe |
| 192.168.15.249 | `Smart Cat Litter Box C20` | spaces |
| 192.168.16.151 | `Meross_Smart_Garage` | underscore |
| 192.168.16.160 | `ESP_554DDD` | underscore |
| 192.168.16.237 / .238 / .239 | `Meross Smart Plug` | space |

  Names with hyphens (`Samsung-Washer`, `Lucas-s-S25`) are accepted.

## History (log rotation on pfSense)

| Log file | Starts | bad name lines |
|---|---|---|
| dhcpd.log.5 | Dec 24 23:20:00 | 3445 |
| dhcpd.log.4 | Dec 25 18:16:00 | 1819 |
| dhcpd.log.3 | Dec 26 14:05:00 | 902 |
| dhcpd.log.2 | Dec 27 18:37:00 | 2613 |
| dhcpd.log.1 | Dec 28 21:24:00 | 667 |
| dhcpd.log.0 | Dec 29 20:25:00 | 1135 |
| dhcpd.log (now) | Dec 30 22:43:00 | 226 |
| dhcpd.log.8.gz | Jul 16 2025 | 0 |
| dhcpd.log.9.gz | Jul 16 2025 | 0 |

Oldest visible occurrence: Dec 24 23:20:13 (`dhcpleases[16625]`). Logs .6 and .7 are missing,
so nothing before Dec 24 is available. So the error started at least 5 days before this session
and pre-dates every change from it.

## Limit

Which device or event introduced the bad hostnames around Dec 24 was not checked. Logs .6/.7
are gone.

## Follow-up, 2026-12-31 04:16–04:45 MST (read-only)

### Were these devices named before?

| Device (MAC) | Live static mapping before this change | Lease client-hostname |
|---|---|---|
| 84:3e:1d:83:80:65 | opt2 192.168.0.78 hostname `TV-BedroomA`, descr `TV Andre` | `Andre's room TV` (now leasing on GUEST 192.168.128.55) |
| 48:e1:e9:51:0d:51 | opt2 192.168.2.80 hostname `Meross_Smart_Garage`, descr empty | `Meross_Smart_Garage` (now leasing on IoT 192.168.16.151) |
| the other 5 | none | bad names as listed above |

### Static mappings do not change the lease hostname (confirmed)

- `Google-Home-Mini` (e4:f0:42:31:b9:43) is on IoT with a live mapping hostname `Google-Home-Mini-1` (exists since at least 2026-12-17).
  Its lease renewed 2026-12-31 11:35 UTC still has `client-hostname "Google-Home-Mini"`.
- `dhcpleases` only reads the lease file (`/var/dhcpd/var/db/dhcpd.leases`); it has no config/static-mapping lookup (binary strings, no config path).
- Conclusion: the `bad name` line stops only after each device announces a valid hostname. A static mapping
  assigns a clean name for DNS/description only.

### Proposed names (PR fix/dhcp-bad-hostnames)

| Device / original client name | MAC | Interface / VLAN | New IP | Hostname | descr |
|---|---|---|---|---|---|
| Andre's room TV (GUEST lease) | 84:3e:1d:83:80:65 | opt4 GUEST | 192.168.128.62 | `andre-room-tv` | Andre room TV |
| Andre's room TV (old HOME mapping, kept) | 84:3e:1d:83:80:65 | opt2 HOME | 192.168.0.78 | `TV-BedroomA` (unchanged) | Andre room TV |
| Smart Cat Litter Box C20 | 50:78:7d:4c:30:94 | opt2 HOME | 192.168.15.239 | `cat-litter-box-c20` | Smart Cat Litter Box C20 |
| Meross_Smart_Garage (IoT lease) | 48:e1:e9:51:0d:51 | opt5 IoT | 192.168.16.141 | `meross-smart-garage` | Meross_Smart_Garage |
| Meross_Smart_Garage (old HOME mapping, hostname fixed) | 48:e1:e9:51:0d:51 | opt2 HOME | 192.168.2.80 | `meross-smart-garage-home` | Meross_Smart_Garage |
| ESP_554DDD | 2c:f4:32:55:4d:dd | opt5 IoT | 192.168.16.140 | `esp-554ddd` | ESP_554DDD |
| Meross Smart Plug (.237) | c4:e7:ae:00:bd:f6 | opt5 IoT | 192.168.16.142 | `meross-plug-1` | Meross Smart Plug |
| Meross Smart Plug (.238) | c4:e7:ae:00:b7:8a | opt5 IoT | 192.168.16.143 | `meross-plug-2` | Meross Smart Plug |
| Meross Smart Plug (.239) | c4:e7:ae:00:bf:db | opt5 IoT | 192.168.16.144 | `meross-plug-3` | Meross Smart Plug |

- All new IPs were free in config.xml and the leases file, outside the dynamic pools (HOME 192.168.15.240-254,
  GUEST 192.168.128.51-61, IoT 192.168.16.150-254).
- Dry run found one unrelated drift: live opt2 `9c:ae:d3:81:fa:9e` descr is `Livia&amp;apos;s Printer`, manifest
  says `Livia&apos;s Printer`. Not touched by this change.

### Device-side rename needed to stop the log

- Android TV: Google Home app / TV Settings -> Device name, use e.g. `Andre-Room-TV` (no spaces or apostrophe).
- Meross app: rename garage and the 3 plugs to names without spaces (e.g. `Meross-Plug-1`).
- Cat litter: rename in its app without spaces.
- ESP32: ESP_554DDD is the default ESP32 hostname; set a hostname in its firmware (e.g. ESPHome `hostname:`).
