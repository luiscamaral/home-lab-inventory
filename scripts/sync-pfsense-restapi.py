#!/usr/bin/env python3
"""Install the pinned pfSense REST API package (pfrest) from pfsense/restapi.yml.

pfSense upgrades remove this package. This script puts the pinned build back and checks that nothing else changed.

Plan (read-only):
  * the pfSense version must match the pin. If it does not, pin a build for the new version first.
  * shows the installed package version, if any
  * shows whether the live REST API settings match the package's backup file
  * calls the API with the Keychain key `pfsense-api-token`

Apply:
  1. copy /cf/conf/config.xml to /tmp as a snapshot
  2. download the pinned asset on pfSense and check its SHA-256; stop on a mismatch
  3. pkg-static add. The package's POST-INSTALL registers the package, builds its endpoints, restores
     `installedpackages/package[RESTAPI]/conf` from the backup file, adds its own cron jobs and restarts the GUI.
  4. scope check: compare config.xml with the snapshot. Only the RESTAPI package entry, its menu entry and its
     cron jobs may differ. Anything else is reported and the script exits non-zero. It does not roll back by itself.
  5. check the restored settings equal the backup file, and that the API answers with the Keychain key.
It never retries a write.

Usage:
    scripts/sync-pfsense-restapi.py           # plan
    scripts/sync-pfsense-restapi.py --apply   # install, check scope, verify
"""

import argparse
import getpass
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import yaml

SOURCE = Path(__file__).resolve().parents[1] / "pfsense/restapi.yml"
ADMIN_SSH = ["ssh", "-o", "HostName=192.168.32.33", "-o", "HostKeyAlias=[192.168.4.1]:3220",
             "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "pfsense"]
SNAPSHOT = "/tmp/restapi-preinstall-config.xml"

# Compares the REST API settings with the backup file, ignoring empty-value encoding differences.
CONF_PHP = r"""
require_once("config.inc");
function norm($v) { if (is_array($v)) { if ($v === []) { return ""; } ksort($v); return array_map("norm", $v); } return (string) $v; }
$conf = null;
foreach (config_get_path("installedpackages/package", []) as $p) { if ($p["name"] == "RESTAPI") { $conf = $p["conf"] ?? []; } }
$f = "%s";
$backup = is_file($f) ? json_decode(file_get_contents($f), true) : null;
echo json_encode(["registered" => $conf !== null, "backup" => $backup !== null,
                  "match" => $conf !== null && $backup !== null && norm($conf) == norm($backup)]), PHP_EOL;
"""

# Lists every config path that differs between the snapshot and the live config, minus the RESTAPI-owned parts.
SCOPE_PHP = r"""
require_once("config.inc"); require_once("xmlparse.inc");
$pre = parse_xml_config("%s", ["pfsense"]);
$cur = parse_xml_config("/cf/conf/config.xml", ["pfsense"]);
function strip($c) {
    unset($c["revision"]);
    $own = fn($s) => stripos(json_encode($s), "restapi") !== false;
    foreach (["installedpackages/package", "installedpackages/menu", "cron/item"] as $path) {
        [$a, $b] = explode("/", $path);
        if (isset($c[$a][$b]) && is_array($c[$a][$b])) { $c[$a][$b] = array_values(array_filter($c[$a][$b], fn($x) => !$own($x))); }
    }
    return $c;
}
function diffpaths($a, $b, $p, &$out) {
    if (count($out) >= 40) { return; }
    if (is_array($a) && is_array($b)) {
        foreach (array_unique(array_merge(array_keys($a), array_keys($b))) as $k) { diffpaths($a[$k] ?? null, $b[$k] ?? null, "$p/$k", $out); }
    } elseif ($a !== $b) { $out[] = $p; }
}
$out = [];
diffpaths(strip($pre), strip($cur), "", $out);
echo json_encode($out), PHP_EOL;
"""


def ssh(args, stdin=None, timeout=60, check=True):
    result = subprocess.run([*ADMIN_SSH, *args], input=stdin, text=True, capture_output=True,
                            timeout=timeout, check=False)
    if check and result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip())[-800:]
        raise RuntimeError(f"pfSense command {args[0]} failed ({result.returncode}): {detail}")
    return result.stdout.strip()


def php(code, timeout=120):
    return ssh(["php"], stdin=code.join(("<?php\n", "\n")), timeout=timeout)


def installed_version():
    return ssh(["pkg", "query", "%v", "pfSense-pkg-RESTAPI"], check=False) or None


def api_check(url):
    token = subprocess.run(["security", "find-generic-password", "-s", "pfsense-api-token", "-a", getpass.getuser(),
                            "-w"], capture_output=True, text=True, check=False).stdout.strip()
    if not token:
        return "no Keychain item pfsense-api-token"
    req = urllib.request.Request(f"{url}/system/restapi/version", headers={"X-API-Key": token})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.load(resp)
        return f"HTTP {resp.status}, version {body.get('data', {}).get('current_version', '?')}"
    except (OSError, ValueError) as exc:
        return f"FAILED: {exc}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        want = yaml.safe_load(SOURCE.read_text())
        version = ssh(["cat", "/etc/version"])
        if version != want["pfsense_version"]:
            raise RuntimeError(f"pfSense runs {version}, the pin is for {want['pfsense_version']}. "
                               "Pin a build for this version first. No changes made.")
        have = installed_version()
        conf = json.loads(php(CONF_PHP % want["settings_backup"]))
        print(f"pfSense {version}; package installed: {have or 'no'} (pin {want['pkg_version']})")
        print(f"settings registered: {conf['registered']}, backup file: {conf['backup']}, match: {conf['match']}")
        print(f"API: {api_check(want['api_url'])}")
        if have == want["pkg_version"] and conf["match"]:
            print("No changes.")
            return
        if have and have != want["pkg_version"]:
            raise RuntimeError(f"Installed {have} differs from the pin. Upgrades in place are not handled. "
                               "No changes made.")
        if not conf["backup"]:
            raise RuntimeError("The settings backup file is missing; a fresh install would lose the API keys. "
                               "No changes made.")
        print(f"plan: install {want['asset']} ({want['release']}), restore settings from {want['settings_backup']}")
        if not args.apply:
            return
        local = f"/tmp/{want['asset']}"
        url = f"https://github.com/pfrest/pfSense-pkg-RESTAPI/releases/download/{want['release']}/{want['asset']}"
        ssh(["cp", "/cf/conf/config.xml", SNAPSHOT])
        ssh(["fetch", "-q", "-o", local, url], timeout=300)
        digest = ssh(["sha256", "-q", local])
        if digest != want["sha256"]:
            raise RuntimeError(f"SHA-256 mismatch for {want['asset']}: {digest}. Nothing installed.")
        print(f"downloaded and verified {want['asset']}")
        out = ssh(["pkg-static", "add", local], timeout=900)
        print("\n".join(out.splitlines()[-6:]))
        time.sleep(20)  # the package restarts the GUI in the background
        scope = json.loads(php(SCOPE_PHP % SNAPSHOT))
        if scope:
            raise RuntimeError("config.xml changed outside the REST API package: " + ", ".join(scope)
                               + f". Snapshot: {SNAPSHOT} on pfSense. Do not retry; inspect before anything else.")
        print("scope check: only RESTAPI package, menu and cron entries changed")
        conf = json.loads(php(CONF_PHP % want["settings_backup"]))
        if not conf["match"]:
            raise RuntimeError("REST API settings do not match the backup file after install. Do not retry.")
        have = installed_version()
        if have != want["pkg_version"]:
            raise RuntimeError(f"pkg shows {have}, expected {want['pkg_version']}. Do not retry.")
        for _ in range(12):
            result = api_check(want["api_url"])
            if result.startswith("HTTP 200"):
                break
            time.sleep(10)
        print(f"Verified: package {have}, settings restored, API {result}")
        if not result.startswith("HTTP 200"):
            raise RuntimeError("The API does not answer with the Keychain key. Check the GUI and the key.")
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\nRead the live pfSense config before retrying.")


if __name__ == "__main__":
    main()
