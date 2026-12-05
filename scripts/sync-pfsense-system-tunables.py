#!/usr/bin/env python3
"""Sync pfSense system tunables and the PHP memory limit from pfsense/system-tunables.yml.

Manages:
  * sysctl/item entries, matched by tunable name. Tunables not listed in the file are left alone.
  * system/php_memory_limit

Write: PHP on pfSense with the same calls as the GUI pages: config_set_path, write_config and
system_setup_sysctl. It writes once and reads back. It never retries a write.
Check: sysctl -n must show each managed value.
The SSH path is the ADMIN address (igc3). It does not depend on the ix0 trunk.

Usage:
    scripts/sync-pfsense-system-tunables.py           # plan
    scripts/sync-pfsense-system-tunables.py --apply   # write, apply sysctls, verify
"""

import argparse
import base64
import json
import subprocess
import sys
from pathlib import Path

import yaml

SOURCE = Path(__file__).resolve().parents[1] / "pfsense/system-tunables.yml"
ADMIN_SSH = ["ssh", "-o", "HostName=192.168.32.33", "-o", "HostKeyAlias=[192.168.4.1]:3220",
             "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "pfsense"]
INCLUDES = 'require_once("config.inc"); require_once("system.inc"); require_once("util.inc");'

READ_PHP = INCLUDES + r"""
$out = ["php_memory_limit" => (string) config_get_path("system/php_memory_limit", ""), "tunables" => []];
foreach (config_get_path("sysctl/item", []) as $i) { $out["tunables"][$i["tunable"]] = $i; }
echo json_encode($out), PHP_EOL;
"""

WRITE_PHP = INCLUDES + r"""
$w = json_decode(base64_decode("%s"), true);
if (!is_numericint($w["php_memory_limit"]) || $w["php_memory_limit"] < 128 || $w["php_memory_limit"] > get_php_max_memory()) {
    fwrite(STDERR, "php_memory_limit out of range\n"); exit(2);
}
config_set_path("system/php_memory_limit", $w["php_memory_limit"]);
$items = config_get_path("sysctl/item", []);
foreach ($w["tunables"] as $t) {
    $found = false;
    foreach ($items as $i => $item) {
        if ($item["tunable"] == $t["tunable"]) { $items[$i]["value"] = $t["value"]; $items[$i]["descr"] = $t["descr"]; $found = true; }
    }
    if (!$found) { $items[] = $t; }
}
config_set_path("sysctl/item", $items);
write_config("system tunables set by scripts/sync-pfsense-system-tunables.py");
system_setup_sysctl();
echo "written", PHP_EOL;
"""


def ssh(args, stdin=None, timeout=60):
    result = subprocess.run([*ADMIN_SSH, *args], input=stdin, text=True, capture_output=True,
                            timeout=timeout, check=False)
    if result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip())[-500:]
        raise RuntimeError(f"pfSense command {args[0]} failed ({result.returncode}): {detail}")
    return result.stdout.strip()


def php(code, timeout=120):
    return ssh(["php"], stdin=code.join(("<?php\n", "\n")), timeout=timeout)


def desired():
    data = yaml.safe_load(SOURCE.read_text())
    return {"php_memory_limit": str(data["php_memory_limit"]),
            "tunables": [{"tunable": t["tunable"], "value": str(t["value"]), "descr": t["descr"]}
                         for t in data["tunables"]]}


def differences(cur, want):
    diffs = []
    if cur["php_memory_limit"] != want["php_memory_limit"]:
        diffs.append(f"system/php_memory_limit: {cur['php_memory_limit']!r} -> {want['php_memory_limit']!r}")
    tun = cur["tunables"] or {}
    for t in want["tunables"]:
        have = tun.get(t["tunable"])
        if not have or str(have.get("value")) != t["value"] or have.get("descr", "") != t["descr"]:
            diffs.append(f"tunable {t['tunable']}: {(have or {}).get('value', '(missing)')!r} -> {t['value']!r}")
    return diffs


def verify(want):
    for t in want["tunables"]:
        value = ssh(["sysctl", "-n", t["tunable"]])
        if value != t["value"]:
            raise RuntimeError(f"sysctl {t['tunable']} is {value}, expected {t['value']}. It may need a reboot. "
                               "Do not retry.")
    print(f"Verified: {len(want['tunables'])} tunable(s) live, php_memory_limit {want['php_memory_limit']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        want = desired()
        cur = json.loads(php(READ_PHP))
        diffs = differences(cur, want)
        for d in diffs:
            print(d)
        if not diffs:
            print("No changes.")
            verify(want)
            return
        if not args.apply:
            return
        payload = base64.b64encode(json.dumps(want).encode()).decode()
        print(php(WRITE_PHP % payload, timeout=180))
        left = differences(json.loads(php(READ_PHP)), want)
        if left:
            raise RuntimeError(f"Readback differs after the write: {left}. Do not retry; inspect the live config.")
        verify(want)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\nRead the live pfSense config before retrying.")


if __name__ == "__main__":
    main()
