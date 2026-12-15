# Home Assistant (VM 121) and Zigbee

Home Assistant OS runs as Proxmox VM 121 on the IoT VLAN (`192.168.16.2`).
Zigbee2MQTT (add-on `45df7312_zigbee2mqtt`) talks to the SLZB-06P10 coordinator at
`tcp://192.168.2.51:6638` on the HOME VLAN.

## What this folder manages

| File | Live target | Apply with |
| --- | --- | --- |
| `packages/zigbee2mqtt_watchdog.yaml` | `/config/packages/zigbee2mqtt_watchdog.yaml` | `scripts/sync-homeassistant.py --only packages --apply` |
| `packages/ba_ho_presence_control.yaml` | `/config/packages/ba_ho_presence_control.yaml` | `scripts/sync-homeassistant.py --only packages --apply` |
| `backup.yml` | HA backup settings (backup targets) | `scripts/sync-homeassistant.py --only backup --apply` |
| `zigbee2mqtt-cleanup.yml` | Stale Zigbee2MQTT devices and MQTT discovery topics | `scripts/sync-homeassistant.py --only cleanup --apply` |
| `slzb-06p10.yml` | SLZB firmware update settings | `scripts/sync-slzb-settings.py --apply` |

Run each script without `--apply` first. The dry run prints the diff and changes nothing.
Follow rule #1 in `.claude/operating-rules.md`: apply only from merged `main`.

Access: HA has no SSH from the network. The scripts use `ssh proxmox` and `qm guest exec 121`.
Core API calls use the Supervisor token of the Advanced SSH add-on. The token stays inside the VM.

## Watchdog

- Healthy means the bridge is online and at least half of the Zigbee2MQTT devices are available.
- When it is unhealthy for 5 minutes, the watchdog restarts the Zigbee2MQTT add-on.
  It waits at least 10 minutes between restarts.
- After 25 minutes it sends one notification and stops.
- It never resets the SLZB radio. On 2026-12-04 a radio reset every 6 minutes blocked recovery.

## BA-HO presence lights

`group.ba_ho_presence` (door, workbench-2 and ball-1 sensors) turns the Home Office lights on and off.
Both automations skip a Zigbee2MQTT reconnect: if any group sensor became `unavailable` in the last 5 minutes,
they do nothing. A sensor that died earlier does not block them. Before 2026-12-15 the lights-on guard needed all
three sensors to be available, so one dead sensor blocked the room. See
`docs/operations/evidence/2026-12-15-ba-ho-presence-lights-on.md`.

## Backups

- Nightly HA backups go to the local disk and to the NAS (`hassio.hass_nfs_bkp`, NFS on `snas`).
  They include every add-on, so they hold the Zigbee2MQTT folder.
- HA encrypts the backups. The key is in Vault at `secret/homelab/home-assistant/backup_encryption_key`.

## Runbook: update the SLZB radio firmware

A radio flash erases the radio's network memory (NV). Zigbee2MQTT must then restore the network.
It restores it from `coordinator_backup.json`. On 2026-12-04 it formed a new network instead and cleared its device
database. See `docs/operations/evidence/2026-12-04-zigbee2mqtt-outage.md`.

1. Turn off `automation.zigbee2mqtt_watchdog_restart`.
2. Stop the Zigbee2MQTT add-on.
3. Copy `/config/zigbee2mqtt/` to `/config/zigbee2mqtt.pre-flash-<date>/`.
4. Flash the radio from the SLZB web UI. Use only release builds.
5. In `/config/zigbee2mqtt/configuration.yaml`, set `advanced.log_level: info`.
6. Start Zigbee2MQTT. The log must show that it restored the backup.
   It may show a new network or an empty device list instead. Then stop Zigbee2MQTT and copy the step-3 files back.
7. Set `log_level` back to `warning` and turn the watchdog on again.

If the device database was reset anyway, `database.db.backup` holds the old one.
Stop Zigbee2MQTT, copy it over `database.db`, and start Zigbee2MQTT again.

## Firmware decision (2026-12-04)

The radio stays on ZeroStack `20261130` with SLZB-OS v3.4.7. Going back to stock Z-Stack means one more flash.
That flash erases the radio memory again and needs another restore.

Roll back to stock Z-Stack `20250325` and SLZB-OS v3.4.6 if one of these shows up:

- Zigbee2MQTT logs `BUFFER_FULL` or `INVALID_PARAM` errors (ZeroStack issues #24 and #18).
- The SLZB reboots when Zigbee2MQTT connects (issue #31). Check `smlight_device_uptime` on `/metrics`.
- Devices that worked keep going unavailable, or the watchdog fires.

Use the runbook above for the rollback.
