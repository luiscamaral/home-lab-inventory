# Why BA-HO presence lights stopped turning on, 2026-12-15

Collected 2026-12-15 01:23Z to 01:30Z by an agent (pi). Read-only. Sources: HA REST `/api/states`,
websocket `trace/list` and `trace/get` for `automation.ba_ho_presence_lights_on`,
`ssh ha` read of `/homeassistant/packages/ba_ho_presence_control.yaml`, Z2M `database.db` and log.

## Direct observations

- `automation.ba_ho_presence_lights_on` last ran its actions at 2026-12-14 15:40:58Z.
  The traces at 01:07, 01:11, 01:12, 01:19 and 01:20Z all end in `failed_conditions`.
- Trace condition results: mode is `Active` (true), `group.ba_ho_lights` is `off` (true),
  condition 2 is false. Condition 2 is the guard that requires all three presence sensors to be
  not `unavailable`: `ba_ho_presence_door`, `ba_ho_presence_workbench_2`, `ba_ho_presence_ball_1`.
- `binary_sensor.ba_ho_presence_ball_1_occupancy` is `unavailable`. Door and workbench sensors work and report.
- `BA-HO-Presence-Ball-1` (`0xbc33acfffe661633`, Tuya `_TYST11_esvato7m`, battery) was last seen 2026-12-13 19:21Z.
  Z2M marked it offline at 2026-12-14 20:21Z (passive availability timeout 1500 min).
- The same model `BA-AT-Presence-Ball-2` has been silent since 2026-04-08.
- `automation.ba_ho_presence_lights_off` still works (last ran 00:48Z). Its guard checks only the door sensor.

## Cause

The guard was meant to skip short Z2M reconnects. It also blocks for as long as any one sensor is dead.
Ball-1 stopped reporting, so lights-on is blocked even when the other two sensors see presence.

Not confirmed: why Ball-1 stopped. An empty battery is the likely cause.

## Recheck 2026-12-15 22:15Z

- Ball-1 is still `unavailable`. The door and workbench sensors saw presence at 22:10Z and 22:14Z.
  `group.ba_ho_presence` went `on` both times (members: door, workbench-2, ball-1).
- Lights-on runs at 16:57, 17:02, 17:04, 22:10 and 22:14Z all stopped at the same guard.
  The lights went on only by hand (15:47Z and 17:06Z).

## Fix

The package is now in git at `homeassistant/packages/ba_ho_presence_control.yaml`. Both guards, lights on and lights off,
now block only if a group sensor became `unavailable` in the last 5 minutes. Before, lights off checked only the door sensor.
Live template test at 22:19Z: new guard `True`, old guard `False`.
