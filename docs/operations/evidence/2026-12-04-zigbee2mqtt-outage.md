# Zigbee2MQTT outage after the SLZB-06P10 firmware update, 2026-12-04

Collected 2026-12-04 19:16Z to 19:25Z by an agent (pi), from the Mac on the HOME network.
Only read access was used. Nothing on Home Assistant or the SLZB was changed.

## Sources checked

| Source | Access | Method |
| --- | --- | --- |
| SLZB-06P10 at `192.168.2.51` | No login | `GET /ha_info`, `GET /metrics`, TCP checks on ports 80 and 6638 |
| Home Assistant `https://ha.home.lcamaral.com` | Prometheus token from Vault `secret/homelab/home-assistant/metrics_token` | REST `/api/states`, `/api/history/period`, `/api/logbook`, `/api/template` |
| Public SMLIGHT ZeroStack issues on GitHub | Web search | Issues #18, #23, #29, #31 |

Not checked:

- The Zigbee2MQTT add-on log. The Supervisor API and `/api/error_log` returned 404 for this token.
- The automation YAML of `zigbee2mqtt_watchdog_restart`. The config API returned "Resource not found".
- MQTT topics. No MQTT login is stored in Vault.
- `/config/zigbee2mqtt/` files (`coordinator_backup.json`, `database.db`).

## Direct observations

### SLZB-06P10 (19:16Z)

`/ha_info`: model `SLZB-06P10`, radio `CC2674P10`, core `sw_version v3.4.7`,
radio `zb_version 20261130`, `zb_type 0` (coordinator), `fw_channel release`, `sel_fw_channel any`.

`/metrics` at 19:24:03Z and 19:24:18Z:

```
smlight_socket_clients{} 1
smlight_socket_uptime{} 287   -> 302
smlight_device_uptime{} 2834878 -> 2849928   (milliseconds, about 47 min, so boot near 18:37Z)
```

The device did not reset during the checks. The socket client reconnected at about 19:13:18Z and 19:19:16Z.

### Home Assistant update timeline (from the history of the `update.*` entities)

| Time (UTC) | Event |
| --- | --- |
| 2026-11-27 | SLZB core v3.3.1 -> v3.4.6 |
| 2026-12-03 06:11 | Zigbee2MQTT add-on 2.14.3-1 -> 2.14.4-1 (auto update) |
| 2026-12-04 18:34:54 | SLZB radio firmware 20250325 (stock Z-Stack) -> 20261130 (ZeroStack 1.0.0) |
| 2026-12-04 18:36:53 | SLZB core v3.4.6 -> v3.4.7 |
| 2026-12-04 18:40:47 and 18:47:53 | Home Assistant stopped and started twice. Core 2026.11.3 -> 2026.12.0 |

### Zigbee2MQTT state in Home Assistant

- 18:37:02Z: every Zigbee device entity went `unavailable`.
- 18:37:33Z: Zigbee2MQTT reconnected and device entities showed states again.
- After the HA restarts, HA has no Zigbee device entities. `integration_entities("mqtt")` returns 18 entities.
  They are only the two Zigbee2MQTT bridge devices and 8 lock sensors.
- Current bridge device: `zigbee2mqtt_bridge_0x00124b00339da253`, software `2.14.4`, hardware `ZStack3x0 20261129`.
- A second bridge device `zigbee2mqtt_bridge_0x00124b00257aaeee` (software 2.8.0, hardware `ZStack3x0 20250325`) is
  left over from older retained discovery data. It is not active.
- `binary_sensor.zigbee2mqtt_healthy` is `off`, with an empty `fresh_sensors` attribute.
  Before the update, this attribute listed `mb_temperature_humidity_temperature`.
- `automation.zigbee2mqtt_watchdog_restart` fired at 18:54, 19:00, 19:06, 19:10, 19:12 and 19:18 (bridge state changes).
- `button.slzb_06p10_zigbee_restart` (radio chip reset) was pressed at 19:06:01, 19:12:01 and 19:18:01.

Before the update, the watchdog already restarted Zigbee2MQTT about once an hour (2026-11-28 to 2026-12-04).
That pattern is older than this outage.

## External records (not checked on this device)

- SMLIGHT ZeroStack #23: SLZB-OS erases the radio NV memory on every flash. Zigbee2MQTT must restore
  `coordinator_backup.json` on its next start. Until Zigbee2MQTT restarts, the socket stays open but the mesh is silent.
  The maintainer said a fix that drops TCP clients after a flash is coming in an SLZB-OS beta.
- ZeroStack #31: SLZB-OS v3.4.7 resets the device when Zigbee2MQTT connects (CC2674P10, 20261130). Not seen here.
- ZeroStack #29: after ZeroStack 1.0.0, a restored coordinator came up on the wrong channel (SLZB-06P7).
- ZeroStack #24: about 25 % of unicasts fail with BUFFER_FULL on ZeroStack. Z-Stack 20240710 has 0 %.
- ZeroStack #18: on dev CC2674P10 builds, the Zigbee2MQTT bridge stayed connected but the mesh stopped.
  Flashing release firmware fixed it.

## Hypotheses

1. Most likely: the radio flash at 18:34Z erased the coordinator network data. Zigbee2MQTT either did not restore it
   or restored it incorrectly (for example on the wrong channel, as in #29). So the bridge is online, but no device reports.
2. The watchdog makes it worse. It restarts Zigbee2MQTT and resets the radio every 6 minutes.
   A restore or a mesh rejoin cannot finish in that time.
3. Why the device entities are missing from HA after the HA restart is not known. The Zigbee2MQTT log is needed.

## Unknowns

- The Zigbee2MQTT startup result (`restored`, `resumed`, `reset`) and any adapter errors.
- Whether `coordinator_backup.json` predates the flash and matches the old network.
- The Zigbee channel and PAN ID now on the radio, compared with the backup.

## Update 19:30Z to 19:47Z: access, root cause, restore

Access path: `ssh proxmox`, then `qm guest exec 121` (the `ha` CLI and files on the HAOS host). Core service calls went
through the Supervisor API from the `a0d7b954_ssh` add-on container. The project memory note
`project_home_assistant_infra` documents this path.

### Direct observations

- `/config/zigbee2mqtt/database.db` was 2,521 bytes: only the coordinator and groups.
  `database.db.backup` was 87,435 bytes, written 18:37:14Z, with 69 `ieeeAddr` records.
  Zigbee2MQTT cleared its device database at 18:37:14Z, at the first start after the flash.
- `coordinator_backup.json` (rewritten 19:19Z): PAN `0x136c` (4972), channel 15, 29 devices, frame counter 12288.
  These match `configuration.yaml` (`pan_id: 4972`, `channel: 15`).
- The Zigbee2MQTT log level was `warning`, so the startup strategy line (restore or new network) was not logged.
- The automatic HA backups are encrypted (SecureTar). The pre-flash `coordinator_backup.json` inside them was not read.

### Actions (user request "Restore connectivity first", 2026-12-04)

| Time (UTC) | Action | Rollback |
| --- | --- | --- |
| 19:33:21 | `automation.zigbee2mqtt_watchdog_restart` turned off | Turn it on |
| 19:33 | Copied `/config/zigbee2mqtt` to `/config/zigbee2mqtt.pre-restore-20261204T1935Z` | n/a |
| 19:33 | Stopped Zigbee2MQTT. Copied `database.db.backup` over `database.db`. Set `log_level: info` | Copy files back from the dated folder |
| 19:34:02 | Started Zigbee2MQTT. Log: `Zigbee2MQTT started!`. Device discovery published | n/a |
| 19:38 | Set `log_level: warning` again. md5 of `configuration.yaml` matches the dated copy | n/a |

No firmware was flashed. No device was re-paired.

### Result (19:46:44Z)

- 53 of 73 Zigbee2MQTT devices available. 291 MQTT entities in HA.
- `binary_sensor.zigbee2mqtt_healthy` on, bridge on. SLZB socket up for 768 s without a reconnect.
- Still unavailable: 18 battery devices (they wait for their next report), and the mains plugs
  `BA-AT-Computer-Lamp` and `BA-HO-Whiteboard`. `BA-HO-Whiteboard` already failed pings at 18:35Z, before the flash.
- Devices answer coordinator pings, so a frame counter reset is not blocking commands for them.
