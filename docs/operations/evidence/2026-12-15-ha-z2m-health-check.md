# Home Assistant and Zigbee2MQTT health check, 2026-12-15

Collected 2026-12-15 01:08Z to 01:13Z by an agent (pi), from the Mac on the HOME network.
Trigger: the user reported that Zigbee2MQTT "is not working now". Read-only. Nothing was changed.

## Sources checked

| Source | Method |
| --- | --- |
| HA Core `https://ha.home.lcamaral.com` | REST `/api/config`, `/api/states`, `/api/history`, `/api/logbook`, `/api/template` (Keychain `HA-TOKEN`) |
| HA Supervisor | websocket `supervisor/api` `/addons`, `/addons/45df7312_zigbee2mqtt/info` |
| Z2M files and log | `ssh ha` (Advanced SSH add-on, port 34422): `/homeassistant/zigbee2mqtt/` |
| SLZB-06P10 `192.168.2.51` | `GET /ha_info`, `/metrics`, `/api2?action=0&page=7`, TCP 6638 |
| Repo IaC drift | `scripts/sync-homeassistant.py` dry run from `origin/main` `faf75e4` |

Not checked: the Zigbee2MQTT web UI through HA ingress (needs a browser session). No device was switched.

## Direct observations

- HA Core 2026.12.2, state `RUNNING`, not in safe or recovery mode. HA stopped 21:38:04Z and started 21:39Z
  (logbook `Home Assistant stopped`, after HACS card updates at 21:32Z).
- Add-on `45df7312_zigbee2mqtt` 2.14.4-1 `started`, watchdog on. Mosquitto 7.1.3 `started`.
- Z2M process uptime 198,015 s (started 2026-12-12 18:10Z). `bridge/health` publishes. Frontend answers HTTP 200 on
  `45df7312-zigbee2mqtt:8099` inside the HA network.
- SLZB: radio `20261130`, SLZB-OS v3.4.7, `fw_channel release`. `smlight_socket_clients 1`,
  `smlight_socket_uptime 198064` s, so the socket has not dropped since Z2M started.
- `binary_sensor.zigbee2mqtt_healthy` on (46 of 67 devices available). Bridge connection on.
  `automation.zigbee2mqtt_watchdog_restart` last fired 2026-12-04 19:30Z.
- Z2M `database.db`: 67 devices. 47 reported within the last hour. Reports reach HA (latest entity updates 01:09Z).
- Z2M log since 2026-12-12: 5 `error` lines, all single failed commands
  (`BY-Floodlight-North`, `BA-BA-Bathroom-Lights` twice, `BA-HO-CeilingLight-RGBCW`, `GA-Lights-LED-1`).
  `BA-AT-Computer-Lamp`, `BA-HO-Whiteboard` and `BA-HO-Workbench1-Light` often fail the first ping.
  The second ping succeeds, so they flap only rarely.
- IaC dry run: watchdog package in sync, backup targets in sync, cleanup items already absent.
  SLZB OTA page matches `homeassistant/slzb-06p10.yml` (`fw_ch 1`, auto update off, hour 3, every 5 days).

## Unavailable devices (lastSeen in Z2M database.db, UTC)

| Last seen | Devices |
| --- | --- |
| 2025-12-24 to 2025-12-26 | GA-Presence-South, FD-Closed-Sensor, KI-Switch-One, KI-Presence-Ceiling, KI-Presence-Plant-A, BA-HO-Switch-Door-3-keys, HW-Presence-Mirror, KI-Temperature-Humidity, GA-BackDoor-Sensor |
| 2026-02 to 2026-09 | BA-TR-Presence-Sofa, LR-Presence-Ceiling-Fireplace, BA-TR-OldLamp (mains), BA-AT-Presence-Ball-2, BA-AT-Presence-Ceiling, BA-HW-2-Presence, BY-PE-InsectLamp (mains) |
| 2026-11-22 | BY-BackPorch-Temperature |
| 2026-12-04, before the 18:34Z flash | BA-AT-Switch-Control-Main, LR-Switch-6.keys |
| After the 2026-12-04 restore | BA-HO-Temperature (12-07), BA-HO-Presence-Ball-1 (12-13) |

All 88 unavailable MQTT entities were already unavailable before this check. The rows above are older than the
2026-12-04 outage, except the last row.

## Assessment

- Not reproduced: no current HA, Z2M, MQTT or coordinator failure was found at 01:13Z.
- Hypothesis: the report refers to the HA restart at 21:38Z, or to the long-dead battery devices above.
  Most likely causes are empty batteries, devices that left the mesh, or unplugged plugs. That is not confirmed.
- Unknown: whether a specific device or the ingress UI failed for the user. That needs the user's example.

## Other findings

- Z2M `advanced.log_level` is `info`. The 2026-12-04 runbook set it back to `warning`. At `info` the log grows by about 10 MB a day.
  This file is not in repo IaC.
- `homeassistant/README.md` says HA has no SSH from the network. `ssh ha` (`ha.iot.lcamaral.com:34422`) works.
- macOS blocks `scripts/sync-slzb-settings.py` with `Errno 65 No route to host` from the uv and mise Python builds.
  `curl` reaches the device. Local Network permission for Python is the likely cause.
