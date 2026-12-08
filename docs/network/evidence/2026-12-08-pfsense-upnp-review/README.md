# pfSense UPnP IGD & PCP review, 2026-12-08

- Collected: 2026-12-08 07:26 UTC (00:26 MST), read-only, by an agent over `ssh pfsense`.
- Checked on pfSense: `config.xml` (`installedpackages/miniupnpd`), `/var/etc/miniupnpd.conf`, processes,
  `pfctl` anchors, logs (`system`, `routing`, `nginx`), ARP, DHCP static maps and `ifconfig igc0`.
- Checked in the repo: `pfsense/security.yml` on `origin/main` (08c51b4).
- Not checked: the PS5 and NAS clients, the DSM UPnP settings on the NAS, older rotated routing logs.
- No changes were made.

## Direct observations

1. The package is enabled, but no `miniupnpd` process runs. `/var/run/miniupnpd.pid` does not exist.
2. Every start exits at once. `routing.log`, five starts on 2026-12-08 (00:19:04, 00:19:09, 00:22:15, 00:23:43, 00:24:25):

   ```
   miniupnpd[63331]: STUN server not supported, not returning OTHER-ADDRESS / support CHANGE-REQUEST's required ... RFC 5780.
   miniupnpd[63331]: STUN: Performing STUN failed: Device not configured
   miniupnpd[63331]: Performing STUN failed. EXITING
   ```

   The same exit is logged 8 times in the current `routing.log`, the first on 2026-11-26 19:50:51.
   The last start before today was 2026-11-27 01:01:38, and it also exited.
3. The rendered config has `ext_perform_stun=yes`, `ext_stun_host=stun.l.google.com`, `ext_stun_port=19302`.
4. WAN `igc0` has the public address `136.38.130.122/20`. It is not behind CGNAT.
5. The last running daemon (PID 87759, until 2026-11-26 22:20) held mappings for `iport=5060` and `5080`
   at `addr=c0a83b28` (192.168.59.40). That is the FreeSWITCH host from the 2026-11-27 compromise.
6. Listening interfaces: `igc3` (ADMIN), `ix0.10` (HOME), `ix0.28` (SRVAN), `ix0.205` (IoT).
   `secure_mode=yes`. Default deny is on.
7. Live ACL:

   ```
   allow 1024-65535 192.168.0.32 1024-65535   # PS5LA
   allow 1024-65535 192.168.0.38 1024-65535   # PS5LA-Ethernet
   allow 1024-65535 192.168.0.49 1024-65535   # computer-andre
   allow 1024-65535 192.168.2.50 1024-65535   # tnas, "Synology 10gbps IP", MAC 90:09:d0:71:27:11
   deny 1-65535 0.0.0.0/0 1-65535
   ```

8. All four ACL hosts are on HOME (`192.168.0.0/20`, `ix0.10`). None is on ADMIN, SRVAN or IoT.
9. Config revision: `lamaral@127.0.0.1[192.168.0.7] (Local Database): UPnP IGD & PCP: saved settings`, 2026-12-08 00:23.
   Saves at 00:19:04, 00:19:09 and 00:23:43 came from the GUI (`pkg_edit.php?xml=miniupnpd.xml`).

## Drift against `pfsense/security.yml`

The repo lists three ACL entries. The live config has a fourth, `192.168.2.50` (tnas), added in the GUI.
All other fields match.

## Unknowns

- Whether the PS5 or the NAS needs UPnP now. The daemon has not run since 2026-11-26.
- Why the GUI was edited tonight.

## User decision, 2026-12-08 00:3x MST

The user said: "Add nas and select HOME only. Apply it now and let me know if it fix the issue."
Before the PR, the user changed the GUI again. Interfaces became `opt2` (HOME) only, and the NAS entry became
`192.168.1.50` (`bond0.10`, MAC `90:09:d0:1a:5a:09`). The repo now matches that. The PR also turns STUN off,
because STUN is the cause of the exit. The dry run before the PR showed one change: `enable_stun: 'on' -> ''`.

## Follow-up: "Socket operation on non-socket" errors, 2026-12-08 00:40 MST

- The current `routing.log` has 1519 lines of `sendto(udp_shutdown=0) to <group>: Socket operation on non-socket`.
  The groups are `239.255.255.250`, `FF02::C`, `FF05::C` and `FF0E::C`.
- Every one of them belongs to a PID that logged `Performing STUN failed. EXITING`. That covers 11 PIDs, from
  2026-11-26 19:50 to 2026-12-08 00:28. Each failed start logged 44 to 174 of these lines.
- The STUN check runs before the SSDP sockets open. On exit, the shutdown code sends good-bye notices on sockets
  that do not exist yet, so each send fails.
- The rotated logs (`routing.log.0` to `.98`) have 0 of these lines. They show normal shutdowns (PIDs 43577,
  45864, 51381, 6719) with no errors.
- Since the fix (PID 44130, started 00:35:29), the log has 0 of these lines.
- Result: these lines were a side effect of the STUN exit. No separate fix is needed.

Another line seen after the fix, for information only:
`SSDP packet sender 192.168.16.2:48651 (if_index=14) not from a LAN, ignoring`. Interface 14 is `ix0.205` (IoT).
The daemon now listens on HOME only, so it ignores this request, as intended.

## Follow-up: late NAS alert and GUI drift, 2026-12-08 00:51 MST

- The NAS Log Center (`192.168.32.50`) raised an alert at 00:50:21 for `sendto(udp_shutdown=0) to 239.255.255.250:
  Socket operation on non-socket`. On pfSense, the last such line in any `/var/log/*.log` is from 00:28:57. There
  are 0 such lines from 00:29 to 00:51. The NAS Log Center database was not read: the NAS account has no sudo.
- A GUI save at 00:40:35 (`lamaral@192.168.0.7`) restarted miniupnpd cleanly (PID 36521). It also changed the ACL
  entry `192.168.1.50` to `192.168.2.50` and cleared `stun_host` and `stun_port`.
- The user then said: "Use the bind and the 10g, both." The repo now allows both NAS addresses:
  `192.168.1.50` (`bond0.10`) and `192.168.2.50` (`eth4.10`, 10G).
