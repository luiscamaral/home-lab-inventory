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
