#!/usr/bin/env python3
"""
Sync repo-managed SMLIGHT SLZB coordinator settings (firmware update policy).

Source of truth: homeassistant/slzb-06p10.yml
Device API (SLZB-OS v3.4.x, no login set on this device):
  read : GET  /api2?action=0&page=7   -> current values in the respValuesArr response header
  write: POST /settings/saveParams    -> pageId=7, fw_ch, enabled, chkHour, chkInterval
         (the same form fields the web UI sends on Settings -> Firmware update)

Safety: the default is a dry run. --apply writes once, then reads the values back.
Nothing here flashes firmware or restarts the radio.

Usage:
  scripts/sync-slzb-settings.py            # dry run
  scripts/sync-slzb-settings.py --apply
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

SRC = Path(__file__).resolve().parent.parent / "homeassistant" / "slzb-06p10.yml"
FW_CH = {"any": 0, "release": 1, "dev": 2}
PAGE_OTA = 7


def read_live(host: str) -> dict:
    with urllib.request.urlopen(f"http://{host}/api2?action=0&page={PAGE_OTA}", timeout=10) as r:
        hdr = r.headers.get("respValuesArr")
    if not hdr:
        raise RuntimeError("no respValuesArr header: is a web login set on the device?")
    v = json.loads(hdr)
    return {
        "fw_ch": int(v["fw_ch"]),
        "enabled": bool(v["enabled"]),
        "chkHour": int(v["chkHour"]),
        "chkInterval": int(v["chkInterval"]),
    }


def wanted(spec: dict) -> dict:
    o = spec["ota"]
    return {
        "fw_ch": FW_CH[o["fw_channel"]],
        "enabled": bool(o["zigbee_auto_update"]),
        "chkHour": int(o["check_hour"]),
        "chkInterval": int(o["check_interval_days"]),
    }


def write(host: str, want: dict) -> None:
    form = {
        "pageId": str(PAGE_OTA),
        "fw_ch": str(want["fw_ch"]),
        "enabled": "on" if want["enabled"] else "off",
        "chkHour": str(want["chkHour"]),
        "chkInterval": str(want["chkInterval"]),
    }
    req = urllib.request.Request(f"http://{host}/settings/saveParams", data=urllib.parse.urlencode(form).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        if r.status != 200:
            raise RuntimeError(f"saveParams returned HTTP {r.status}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    spec = yaml.safe_load(SRC.read_text())
    host, want = spec["host"], wanted(spec)
    live = read_live(host)
    diff = {k: (live[k], want[k]) for k in want if live[k] != want[k]}
    if not diff:
        print(f"[slzb] {host}: in sync {live}")
        return 0
    for k, (a, b) in diff.items():
        print(f"[slzb] {host}: {k}: live={a} repo={b}")
    if not args.apply:
        print("Dry run. Re-run with --apply.")
        return 0
    write(host, want)
    got = read_live(host)
    if got != want:
        raise RuntimeError(f"[slzb] read-back mismatch: {got} != {want}")
    print(f"[slzb] applied, read back: {got}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
