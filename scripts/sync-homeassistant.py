#!/usr/bin/env python3
"""
Sync repo-managed Home Assistant settings to the HA VM (Proxmox VM 121, HAOS).

Sources of truth (homeassistant/):
  packages/<name>.yaml          -> /config/packages/<name>.yaml (must already be !include'd)
  backup.yml                    -> backup settings (websocket backup/config/update)
  zigbee2mqtt-cleanup.yml       -> stale Zigbee2MQTT devices and bridge discovery topics

Access path (HA has no SSH from the network):
  ssh proxmox -> sudo -A qm guest exec 121 -> HAOS host shell
  Core REST and websocket calls use the SUPERVISOR_TOKEN of the "Advanced SSH" add-on
  (app_a0d7b954_ssh), which has Home Assistant API access. The token never leaves the VM.

Safety:
  * The default is a dry run. It reads live state and prints the diff. It changes nothing.
  * Packages: the live file is backed up to /config/packages.bak/, then `ha core check` runs.
    If the check fails, the backup is restored and nothing is reloaded.
  * Each part reads the result back after --apply.

Usage:
  scripts/sync-homeassistant.py                          # dry run, all parts
  scripts/sync-homeassistant.py --only packages --apply
  scripts/sync-homeassistant.py --only backup --apply
  scripts/sync-homeassistant.py --only cleanup --apply
"""

from __future__ import annotations

import argparse
import base64
import difflib
import hashlib
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "homeassistant"
VMID = 121
PVE_SUDO = "SUDO_ASKPASS=$HOME/.config/bin/answer.sh sudo -A"
HA_CONFIG = "/mnt/data/supervisor/homeassistant"
SSH_ADDON = "app_a0d7b954_ssh"
SUPERVISOR = "172.30.32.2"

WS_CLIENT = r'''
import asyncio, base64, json, os, sys, aiohttp
async def main():
    msgs = json.loads(base64.b64decode(sys.argv[1]))
    out = []
    async with aiohttp.ClientSession() as s:
        async with s.ws_connect("http://%s/core/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": os.environ["T"]})
            if (await ws.receive_json()).get("type") != "auth_ok":
                print(json.dumps([{"success": False, "error": "auth failed"}])); return
            for i, m in enumerate(msgs, 1):
                m["id"] = i
                await ws.send_json(m)
                while True:
                    r = await ws.receive_json()
                    if r.get("id") == i and r.get("type") == "result":
                        break
                out.append(r)
    print(json.dumps(out))
asyncio.run(main())
''' % SUPERVISOR


def agent_exec(script: str, timeout: int = 60) -> tuple[int, str]:
    """Run a shell script on the HAOS host through the Proxmox guest agent."""
    b64 = base64.b64encode(script.encode()).decode()
    inner = f"{PVE_SUDO} qm guest exec {VMID} --timeout {timeout} -- /bin/sh -c {shlex.quote(f'echo {b64} | base64 -d | sh')}"
    r = subprocess.run(["ssh", "proxmox", inner], capture_output=True, text=True, timeout=timeout + 30)
    start = r.stdout.find("{")
    if start < 0:
        raise RuntimeError(f"no JSON from qm guest exec (exit {r.returncode}): {(r.stderr or r.stdout)[:300]}")
    data = json.loads(r.stdout[start:])
    return int(data.get("exitcode", 1)), data.get("out-data", "") + data.get("err-data", "")


def read_file(path: str) -> tuple[int, str]:
    """Read a file on the HAOS host. The guest agent mangles UTF-8 in out-data, so read it as base64."""
    code, out = agent_exec(f"base64 < {shlex.quote(path)}")
    if code != 0:
        return code, ""
    return 0, base64.b64decode("".join(out.split())).decode()


def ws(msgs: list[dict]) -> list[dict]:
    """Send websocket commands to HA Core. Returns the result messages."""
    client = base64.b64encode(WS_CLIENT.encode()).decode()
    payload = base64.b64encode(json.dumps(msgs).encode()).decode()
    script = (
        f"echo {client} | base64 -d > /tmp/.hasync_ws.py; "
        f"T=$(docker exec {SSH_ADDON} printenv SUPERVISOR_TOKEN); "
        f"docker exec -i -e T=\"$T\" homeassistant python3 - {payload} < /tmp/.hasync_ws.py; "
        "rc=$?; rm -f /tmp/.hasync_ws.py; exit $rc"
    )
    code, out = agent_exec(script, timeout=90)
    line = next((ln for ln in out.splitlines() if ln.startswith("[")), None)
    if code != 0 or line is None:
        raise RuntimeError(f"websocket call failed: {out[-400:]}")
    res = json.loads(line)
    for m, r in zip(msgs, res):
        if not r.get("success"):
            raise RuntimeError(f"websocket {m['type']} failed: {r.get('error')}")
    return [r.get("result") for r in res]


def call_service(domain: str, service: str, data: dict) -> None:
    body = base64.b64encode(json.dumps(data).encode()).decode()
    script = (
        f"docker exec {SSH_ADDON} sh -c 'echo {body} | base64 -d | curl -sf -o /dev/null -w %{{http_code}} -X POST "
        f"-H \"Authorization: Bearer $SUPERVISOR_TOKEN\" -H Content-Type:application/json "
        f"--data-binary @- http://supervisor/core/api/services/{domain}/{service}'"
    )
    code, out = agent_exec(script)
    if code != 0 or not out.strip().startswith("200"):
        raise RuntimeError(f"service {domain}.{service} failed: {out[-300:]}")


# --------------------------------------------------------------------------- packages

def sync_packages(apply: bool) -> bool:
    changed = False
    code, cfg = read_file(f"{HA_CONFIG}/configuration.yaml")
    if code != 0:
        raise RuntimeError("cannot read configuration.yaml")
    for src in sorted((SRC / "packages").glob("*.yaml")):
        name = src.name
        if f"packages/{name}" not in cfg:
            raise RuntimeError(f"{name} is not !include'd under homeassistant.packages in configuration.yaml")
        want = src.read_text()
        code, live = read_file(f"{HA_CONFIG}/packages/{name}")
        if code != 0:
            live = ""
        if live == want:
            print(f"[packages] {name}: in sync")
            continue
        changed = True
        print(f"[packages] {name}: differs")
        sys.stdout.writelines(difflib.unified_diff(live.splitlines(True), want.splitlines(True), f"live/{name}", f"repo/{name}"))
        if not apply:
            continue
        ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        b64 = base64.b64encode(want.encode()).decode()
        dst = f"{HA_CONFIG}/packages/{name}"
        bak = f"{HA_CONFIG}/packages.bak/{name}.{ts}"
        script = (
            f"set -e; mkdir -p {HA_CONFIG}/packages.bak; "
            f"[ -f {dst} ] && cp -p {dst} {bak} || true; "
            f"echo {b64} | base64 -d > {dst}.new && mv {dst}.new {dst}; "
            f"if ! ha core check >/tmp/.hacheck 2>&1; then cat /tmp/.hacheck; "
            f"[ -f {bak} ] && cp -p {bak} {dst}; echo CHECK_FAILED_RESTORED; exit 3; fi; "
            f"sha256sum {dst}"
        )
        code, out = agent_exec(script, timeout=300)
        if code != 0:
            raise RuntimeError(f"{name}: config check failed, live file restored:\n{out[-1500:]}")
        if hashlib.sha256(want.encode()).hexdigest() not in out:
            raise RuntimeError(f"{name}: read-back hash mismatch: {out}")
        print(f"[packages] {name}: written, ha core check OK, backup {bak}")
        call_service("template", "reload", {})
        call_service("automation", "reload", {})
        print("[packages] template + automation reloaded")
    return changed


# --------------------------------------------------------------------------- backup

def sync_backup(apply: bool) -> bool:
    want = yaml.safe_load((SRC / "backup.yml").read_text())["create_backup"]
    [info, agents] = ws([{"type": "backup/config/info"}, {"type": "backup/agents/info"}])
    live = info["config"]["create_backup"]
    known = {a["agent_id"] for a in agents["agents"]}
    missing = set(want["agent_ids"]) - known
    if missing:
        raise RuntimeError(f"backup agents not available on HA: {sorted(missing)}")
    if sorted(live["agent_ids"]) == sorted(want["agent_ids"]):
        print(f"[backup] agent_ids in sync: {live['agent_ids']}")
        return False
    print(f"[backup] agent_ids: live={live['agent_ids']} repo={want['agent_ids']}")
    if apply:
        ws([{"type": "backup/config/update", "create_backup": {"agent_ids": want["agent_ids"]}}])
        [info] = ws([{"type": "backup/config/info"}])
        got = info["config"]["create_backup"]["agent_ids"]
        if sorted(got) != sorted(want["agent_ids"]):
            raise RuntimeError(f"[backup] read-back mismatch: {got}")
        print(f"[backup] applied, read back: {got}")
    return True


# --------------------------------------------------------------------------- cleanup

def find_devices(registry: list[dict], ident: str) -> list[dict]:
    return [d for d in registry if any(i[0] == "mqtt" and i[1] == ident for i in d.get("identifiers", []))]


def sync_cleanup(apply: bool) -> bool:
    spec = yaml.safe_load((SRC / "zigbee2mqtt-cleanup.yml").read_text())
    [registry] = ws([{"type": "config/device_registry/list"}])
    changed = False

    for dev in spec.get("z2m_remove_devices", []):
        hits = find_devices(registry, f"zigbee2mqtt_{dev['ieee']}")
        if not hits:
            print(f"[cleanup] device {dev['name']} ({dev['ieee']}): already absent")
            continue
        changed = True
        print(f"[cleanup] device {dev['name']} ({dev['ieee']}): present -> force remove from Zigbee2MQTT")
        if apply:
            call_service("mqtt", "publish", {
                "topic": "zigbee2mqtt/bridge/request/device/remove",
                "payload": json.dumps({"id": dev["ieee"], "force": True}),
            })

    for br in spec.get("stale_bridges", []):
        hits = find_devices(registry, f"zigbee2mqtt_bridge_{br['coordinator_ieee']}")
        if not hits:
            print(f"[cleanup] stale bridge {br['coordinator_ieee']}: already absent")
            continue
        changed = True
        [dbg] = ws([{"type": "mqtt/device/debug_info", "device_id": hits[0]["id"]}])
        topics = sorted({e["discovery_data"]["topic"] for e in dbg.get("entities", []) if e.get("discovery_data")})
        print(f"[cleanup] stale bridge {br['coordinator_ieee']}: present, {len(topics)} retained discovery topics")
        for t in topics:
            print(f"    clear retained {t}")
        if apply:
            for t in topics:
                call_service("mqtt", "publish", {"topic": t, "payload": "", "retain": True})

    if apply and changed:
        time.sleep(15)
        [registry] = ws([{"type": "config/device_registry/list"}])
        left = [d["ieee"] for d in spec.get("z2m_remove_devices", []) if find_devices(registry, f"zigbee2mqtt_{d['ieee']}")]
        left += [b["coordinator_ieee"] for b in spec.get("stale_bridges", [])
                 if find_devices(registry, f"zigbee2mqtt_bridge_{b['coordinator_ieee']}")]
        if left:
            raise RuntimeError(f"[cleanup] still present after apply: {left}")
        print("[cleanup] verified: all listed objects are gone")
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="make changes (default: dry run)")
    ap.add_argument("--only", choices=["packages", "backup", "cleanup"], action="append")
    args = ap.parse_args()
    parts = args.only or ["packages", "backup", "cleanup"]
    changed = False
    for p in parts:
        changed |= {"packages": sync_packages, "backup": sync_backup, "cleanup": sync_cleanup}[p](args.apply)
    if not args.apply:
        print("\nDry run." + (" Changes pending; re-run with --apply." if changed else " Nothing to do."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
