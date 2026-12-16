#!/usr/bin/env python3
"""Sync the printer internet block from pfsense/printers.yml.

Manages, matched by name or fixed tracker ID:
  * host alias with the printer addresses (aliases/alias)
  * network alias with the destinations printers may reach (aliases/alias)
  * one floating quick block rule on HOME: printers -> NOT local destinations (filter/rule).
    It is placed right after the leading floating rules of sync-pfsense-security.py and
    sync-pfsense-nordvpn.py.

Write: PHP on pfSense with the same calls as the GUI pages: config_set_path, write_config,
filter_configure. It writes once and reads back. It never retries a write.
After the write it kills the pf states of the printer addresses, so a connection that was
already open to the internet cannot carry on past the new rule.
The SSH path is the ADMIN address (igc3). It does not depend on the ix0 trunk.

Usage:
    scripts/sync-pfsense-printers.py           # plan
    scripts/sync-pfsense-printers.py --apply   # write, reload, kill printer states, verify
"""

import argparse
import base64
import ipaddress
import json
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "pfsense/printers.yml"
SECURITY = ROOT / "pfsense/security.yml"
NORDVPN = ROOT / "pfsense/nordvpn.yml"
WHO = "scripts/sync-pfsense-printers.py"
ADMIN_SSH = ["ssh", "-o", "HostName=192.168.32.33", "-o", "HostKeyAlias=[192.168.4.1]:3220",
             "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "pfsense"]
WRITE_FUNCTIONS = ("config_get_path", "config_set_path", "write_config", "filter_configure")
INCLUDES = 'require_once("config.inc"); require_once("filter.inc"); require_once("util.inc");'
RULE_KEYS = ("type", "interface", "ipprotocol", "direction", "quick", "floating", "source", "destination",
             "descr")

READ_PHP = INCLUDES + r"""
$want = json_decode(base64_decode("%s"), true);
$out = ["aliases" => [], "rule" => null, "lead" => 0];
foreach (config_get_path("aliases/alias", []) as $a) {
    if (in_array($a["name"], $want["aliases"], true)) { $out["aliases"][$a["name"]] = $a; }
}
$leading = true;
foreach (config_get_path("filter/rule", []) as $i => $r) {
    $t = (string) ($r["tracker"] ?? "");
    if ($t === $want["tracker"]) { $r["_index"] = $i; $out["rule"] = $r; }
    if ($leading && in_array($t, $want["before"], true)) { $out["lead"]++; } else { $leading = false; }
}
echo json_encode($out), PHP_EOL;
"""

PREFLIGHT_PHP = INCLUDES + r"""
foreach (%s as $f) { if (!function_exists($f)) { echo $f, PHP_EOL; } }
"""

WRITE_PHP = INCLUDES + r"""
$w = json_decode(base64_decode("%s"), true);
foreach ($w["aliases"] as $a) {
    foreach (explode(" ", $a["address"]) as $x) {
        if (!is_ipaddrv4($x) && !is_subnetv4($x)) { fwrite(STDERR, "bad address $x\n"); exit(2); }
    }
}
$names = array_map(fn($a) => $a["name"], $w["aliases"]);
$aliases = array_values(array_filter(config_get_path("aliases/alias", []), fn($a) => !in_array($a["name"], $names, true)));
config_set_path("aliases/alias", array_merge($aliases, $w["aliases"]));
$rules = config_get_path("filter/rule", []);
$old = null;
foreach ($rules as $r) { if ((string) ($r["tracker"] ?? "") === $w["rule"]["tracker"]) { $old = $r; } }
$rules = array_values(array_filter($rules, fn($r) => (string) ($r["tracker"] ?? "") !== $w["rule"]["tracker"]));
$lead = 0;
foreach ($rules as $r) { if (in_array((string) ($r["tracker"] ?? ""), $w["before"], true)) { $lead++; } else { break; } }
$now = (string) time();
$new = $w["rule"];
$new["created"] = $old["created"] ?? ["time" => $now, "username" => $w["who"]];
$new["updated"] = ["time" => $now, "username" => $w["who"]];
array_splice($rules, $lead, 0, [$new]);
config_set_path("filter/rule", $rules);
write_config("printers: internet block set by " . $w["who"]);
$rv = filter_configure();
echo "written, filter_configure=", var_export($rv, true), PHP_EOL;
"""


def run(args, stdin=None, timeout=60, check=True):
    # ssh joins args with spaces and the remote shell splits them again: quote any arg that has a space.
    result = subprocess.run([*ADMIN_SSH, *args], input=stdin, text=True, capture_output=True,
                            timeout=timeout, check=False)
    if check and result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip())[-500:]
        raise RuntimeError(f"pfSense command {args[0]} failed ({result.returncode}): {detail}")
    return result.stdout.strip()


def php(code, timeout=60):
    return run(["php"], stdin=code.join(("<?php\n", "\n")), timeout=timeout)


def b64(data):
    return base64.b64encode(json.dumps(data).encode()).decode()


def desired():
    data = yaml.safe_load(SOURCE.read_text())
    p, d, r = data["printers"], data["local_destinations"], data["rule"]
    first, last = (ipaddress.IPv4Address(p["range"][k]) for k in ("first", "last"))
    ips = [str(first + i) for i in range(int(last) - int(first) + 1)]
    if [str(ipaddress.IPv4Address(s["ip"])) for s in p["slots"]] != ips:
        raise ValueError(f"printers.slots must list every address of the range {first}-{last}, in order")
    nets = [str(ipaddress.IPv4Network(n["net"])) for n in d["networks"]]
    for ip in ips:
        if not any(ipaddress.IPv4Address(ip) in ipaddress.IPv4Network(n) for n in nets):
            raise ValueError(f"printer {ip} is outside local_destinations; the rule cannot be right")
    sec = yaml.safe_load(SECURITY.read_text())["blocklist"]["trackers"]
    vpn = yaml.safe_load(NORDVPN.read_text())["rules"]["trackers"]
    rule = {"tracker": str(r["tracker"]), "type": "block", "interface": r["interface"], "ipprotocol": "inet",
            "direction": "in", "quick": "yes", "floating": "yes", "statetype": "keep state",
            "source": {"address": p["alias"]}, "destination": {"address": d["alias"], "not": ""},
            "descr": r["descr"]}
    if r.get("log"):
        rule["log"] = ""
    return {
        "who": WHO,
        "aliases": [
            {"name": p["alias"], "type": "host", "address": " ".join(ips), "descr": p["descr"],
             "detail": "||".join(s["note"] for s in p["slots"])},
            {"name": d["alias"], "type": "network", "address": " ".join(nets), "descr": d["descr"],
             "detail": "||".join(n["note"] for n in d["networks"])},
        ],
        "rule": rule,
        "log": bool(r.get("log")),
        "printers": ips,
        "before": [str(t) for t in (*sec.values(), *vpn.values())],
    }


def live(want):
    return json.loads(php(READ_PHP % b64({"aliases": [a["name"] for a in want["aliases"]],
                                          "tracker": want["rule"]["tracker"], "before": want["before"]})))


def differences(cur, want):
    diffs = []
    for a in want["aliases"]:
        have = cur["aliases"].get(a["name"]) if cur["aliases"] else None
        bad = [k for k in ("type", "address", "descr", "detail") if (have or {}).get(k) != a[k]]
        if bad:
            diffs.append(f"alias {a['name']}: {'update ' + ', '.join(bad) if have else 'add'} -> {a['address']!r}")
    r, w = cur["rule"], want["rule"]
    if not r:
        diffs.append(f"floating rule {w['tracker']}: add ({w['descr']})")
        return diffs
    bad = [k for k in RULE_KEYS if r.get(k) != w[k]]
    if ("log" in r) != want["log"]:
        bad.append("log")
    if "disabled" in r or r.get("protocol"):
        bad.append("enabled/protocol")
    if bad:
        diffs.append(f"floating rule {w['tracker']}: fix {', '.join(bad)}")
    if r["_index"] != cur["lead"]:
        diffs.append(f"floating rule {w['tracker']}: move from index {r['_index']} to {cur['lead']}")
    return diffs


def verify(want):
    alias, tracker = want["aliases"][0]["name"], want["rule"]["tracker"]
    for _ in range(12):
        table = sorted(run(["pfctl", "-t", alias, "-T", "show"], check=False).split())
        loaded = run(["grep", "-c", f"'ridentifier {tracker}'", "/tmp/rules.debug"], check=False)
        if table == sorted(want["printers"]) and loaded not in ("", "0"):
            break
        time.sleep(5)
    else:
        raise RuntimeError(f"pf table {table} or rule ({loaded} lines) not as expected after 60 s. Do not retry.")
    print(f"Verified: pf table {alias} = {table}; rule {tracker} loaded ({loaded} line in rules.debug).")


def kill_states(want):
    for ip in want["printers"]:
        out = subprocess.run([*ADMIN_SSH, "pfctl", "-k", ip], text=True, capture_output=True, timeout=30,
                             check=False)
        print(f"states from {ip}: {(out.stderr or out.stdout).strip().splitlines()[-1:] or ['none']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        missing = php(PREFLIGHT_PHP % f"json_decode('{json.dumps(WRITE_FUNCTIONS)}', true)").split()
        if missing:
            raise RuntimeError(f"pfSense lacks PHP functions the write needs: {missing}. No changes made.")
        want = desired()
        diffs = differences(live(want), want)
        for d in diffs:
            print(d)
        if not diffs:
            print("No changes.")
            return
        if not args.apply:
            return
        print(php(WRITE_PHP % b64(want), timeout=180))
        left = differences(live(want), want)
        if left:
            raise RuntimeError(f"Readback differs after the write: {left}. Do not retry; inspect the live config.")
        verify(want)
        kill_states(want)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\nRead the live pfSense config before retrying.")


if __name__ == "__main__":
    main()
