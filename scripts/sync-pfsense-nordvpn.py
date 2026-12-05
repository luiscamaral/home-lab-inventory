#!/usr/bin/env python3
"""Sync the NordVPN (NordLynx / WireGuard) client on pfSense from pfsense/nordvpn.yml.

Manages, in this order:
  1. the pfSense-pkg-WireGuard package (pkg install, which runs the package's own POST-INSTALL)
  2. WireGuard settings, the tunnel and its single NordVPN peer (installedpackages/wireguard),
     written with the package's own wg_do_*_post functions and applied with wg_tunnel_sync
  3. the assigned interface and its gateway (interfaces/<name>, gateways/gateway_item)
  4. two host/network aliases and two floating rules, matched by fixed tracker IDs:
     * route: pass in on HOME from the hosts alias to anything outside the bypass alias,
       via the NordVPN gateway, tagged, with the scavenger limiters
     * kill switch: block out on every WAN for packets with that tag
     They sit right after the IOC block rules that scripts/sync-pfsense-security.py keeps on top.

Secret: the NordLynx private key comes from the Nord API at apply time. The API is called with the access token in
the macOS Keychain item `nordvpn-access-token`. The key goes to pfSense on SSH stdin and is never printed.

Write: PHP on pfSense with the same calls as the GUI pages. It writes once and reads back. It never retries a write.
The SSH path is the ADMIN address (igc3). It does not depend on the ix0 trunk.

Usage:
    scripts/sync-pfsense-nordvpn.py              # plan
    scripts/sync-pfsense-nordvpn.py --apply      # write, reload, verify
    scripts/sync-pfsense-nordvpn.py --recommend  # list NordVPN P2P WireGuard servers near this network
Run with: uv run --no-project --with pyyaml scripts/sync-pfsense-nordvpn.py
"""

import argparse
import base64
import getpass
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "pfsense/nordvpn.yml"
SECURITY = ROOT / "pfsense/security.yml"
KEYCHAIN_SERVICE = "nordvpn-access-token"
NORD_API = "https://api.nordvpn.com/v1"
ADMIN_SSH = ["ssh", "-o", "HostName=192.168.32.33", "-o", "HostKeyAlias=[192.168.4.1]:3220",
             "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "pfsense"]
BASE_INCLUDES = 'require_once("config.inc"); require_once("functions.inc"); require_once("filter.inc");' \
                ' require_once("util.inc"); require_once("interfaces.inc"); require_once("gwlb.inc");'
WG_INCLUDES = BASE_INCLUDES + ' require_once("wireguard/includes/wg.inc");'

READ_PHP = BASE_INCLUDES + r"""
$w = json_decode(base64_decode("%s"), true);
$out = ["pkg" => file_exists("/usr/local/pkg/wireguard/includes/wg.inc"), "wg_enable" => null, "tunnel" => null,
        "peers" => [], "interface" => config_get_path("interfaces/" . $w["ifname"]), "if_owner" => null,
        "gateway" => null, "aliases" => [], "rules" => [], "lead" => 0, "floating_first" => null];
$out["wg_enable"] = config_get_path("installedpackages/wireguard/config/0/enable");
foreach (config_get_path("installedpackages/wireguard/tunnels/item", []) as $t) {
    if ($t["name"] == $w["tun"]) { $t["privatekey_set"] = !empty($t["privatekey"]); unset($t["privatekey"]); $out["tunnel"] = $t; }
}
foreach (config_get_path("installedpackages/wireguard/peers/item", []) as $i => $p) {
    if ($p["tun"] == $w["tun"]) { unset($p["presharedkey"]); $p["_index"] = $i; $out["peers"][] = $p; }
}
foreach (config_get_path("interfaces", []) as $k => $v) { if ($v["if"] == $w["tun"]) { $out["if_owner"] = $k; } }
foreach (config_get_path("gateways/gateway_item", []) as $g) { if ($g["name"] == $w["gw"]) { $out["gateway"] = $g; } }
foreach (config_get_path("aliases/alias", []) as $a) { if (in_array($a["name"], $w["aliases"], true)) { $out["aliases"][$a["name"]] = $a; } }
$lead = true;
foreach (config_get_path("filter/rule", []) as $i => $r) {
    $t = (string) ($r["tracker"] ?? "");
    if ($lead && in_array($t, $w["ioc"], true)) { $out["lead"]++; } else { $lead = false; }
    if (in_array($t, $w["trackers"], true)) { $r["_index"] = $i; $out["rules"][] = $r; }
}
echo json_encode($out), PHP_EOL;
"""

PUBKEY_PHP = WG_INCLUDES + r"""
$k = wg_gen_publickey(base64_decode("%s"));
echo $k["pubkey"], PHP_EOL;
"""

WG_WRITE_PHP = WG_INCLUDES + r"""
$w = json_decode(base64_decode("%s"), true);
$errors = []; $tuns = [];
if (!wg_is_service_enabled() || config_get_path("installedpackages/wireguard/config/0/enable") != "on") {
    $r = wg_do_settings_post(["enable" => "yes", "keep_conf" => "yes", "resolve_interval" => "300",
        "resolve_interval_track" => "no", "interface_group" => "all", "hide_secrets" => "yes", "hide_peers" => "yes"]);
    $errors = array_merge($errors, $r["input_errors"]);
}
if (empty($errors) && $w["tunnel_post"]) {
    $r = wg_do_tunnel_post($w["tunnel_post"]);
    $errors = array_merge($errors, $r["input_errors"]); $tuns = array_merge($tuns, (array) $r["tuns_to_sync"]);
}
if (empty($errors) && $w["peer_post"]) {
    $r = wg_do_peer_post($w["peer_post"]);
    $errors = array_merge($errors, $r["input_errors"]); $tuns = array_merge($tuns, (array) $r["tuns_to_sync"]);
}
if (!empty($errors)) { fwrite(STDERR, "validation: " . implode("; ", $errors) . "\n"); exit(2); }
wg_toggle_wireguard();
$s = wg_tunnel_sync(array_values(array_unique($tuns)), true, true);
echo "wireguard written, tunnel_sync ret_code=", $s["ret_code"], PHP_EOL;
"""

NET_WRITE_PHP = BASE_INCLUDES + r"""
$w = json_decode(base64_decode("%s"), true);
$ifname = $w["ifname"];
$cur = config_get_path("interfaces/$ifname");
if ($cur && $cur["if"] != $w["interface"]["if"]) { fwrite(STDERR, "$ifname is already used by {$cur["if"]}\n"); exit(2); }
config_set_path("interfaces/$ifname", $w["interface"]);
$gws = array_values(array_filter(config_get_path("gateways/gateway_item", []), fn($g) => $g["name"] != $w["gateway"]["name"]));
$gws[] = $w["gateway"];
config_set_path("gateways/gateway_item", $gws);
write_config("nordvpn: interface and gateway set by scripts/sync-pfsense-nordvpn.py");
interface_configure($ifname, true);
system_routing_configure();
setup_gateways_monitor();
$rv = filter_configure();
echo "network written, filter_configure=", var_export($rv, true), PHP_EOL;
"""

POLICY_WRITE_PHP = BASE_INCLUDES + r"""
$w = json_decode(base64_decode("%s"), true);
$names = array_map(fn($a) => $a["name"], $w["aliases"]);
$aliases = array_values(array_filter(config_get_path("aliases/alias", []), fn($a) => !in_array($a["name"], $names, true)));
config_set_path("aliases/alias", array_merge($aliases, $w["aliases"]));
$rules = array_values(array_filter(config_get_path("filter/rule", []),
    fn($r) => !in_array((string) ($r["tracker"] ?? ""), $w["trackers"], true)));
$lead = 0;
foreach ($rules as $r) { if (in_array((string) ($r["tracker"] ?? ""), $w["ioc"], true)) { $lead++; } else { break; } }
$now = (string) time(); $who = "scripts/sync-pfsense-nordvpn.py";
$new = [];
foreach ($w["rules"] as $r) { $r["created"] = ["time" => $now, "username" => $who]; $r["updated"] = $r["created"]; $new[] = $r; }
array_splice($rules, $lead, 0, $new);
config_set_path("filter/rule", $rules);
write_config("nordvpn: policy route and kill switch set by scripts/sync-pfsense-nordvpn.py");
$rv = filter_configure();
echo "policy written, filter_configure=", var_export($rv, true), PHP_EOL;
"""


def run(args, stdin=None, timeout=60, check=True):
    result = subprocess.run([*ADMIN_SSH, *args], input=stdin, text=True, capture_output=True,
                            timeout=timeout, check=False)
    if check and result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip())[-500:]
        raise RuntimeError(f"pfSense command {args[0]} failed ({result.returncode}): {detail}")
    return result.stdout.strip()


def php(code, timeout=120):
    return run(["php"], stdin=code.join(("<?php\n", "\n")), timeout=timeout)


def b64(data):
    return base64.b64encode((data if isinstance(data, str) else json.dumps(data)).encode()).decode()


def keychain_token():
    result = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE,
                             "-a", getpass.getuser(), "-w"], capture_output=True, text=True, check=False)
    return result.stdout.strip() or None


def nord_private_key(token):
    req = urllib.request.Request(f"{NORD_API}/users/services/credentials")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"token:{token}".encode()).decode())
    with urllib.request.urlopen(req, timeout=20) as resp:
        key = json.load(resp).get("nordlynx_private_key")
    if not key:
        raise RuntimeError("Nord API returned no nordlynx_private_key. Check the token scope.")
    return key


def recommend():
    query = urllib.parse.urlencode({"filters[servers_groups][identifier]": "legacy_p2p",
                                    "filters[servers_technologies][identifier]": "wireguard_udp", "limit": 8})
    with urllib.request.urlopen(f"{NORD_API}/servers/recommendations?{query}", timeout=20) as resp:
        servers = json.load(resp)
    for s in servers:
        pk = next((m["value"] for t in s["technologies"] if t["identifier"] == "wireguard_udp"
                   for m in t.get("metadata", []) if m["name"] == "public_key"), None)
        city = s["locations"][0]["country"]["city"]["name"]
        print(f"{s['hostname']:24} {s['station']:16} load={s['load']:3} {city:20} {pk}")


def desired():
    d = yaml.safe_load(SOURCE.read_text())
    ioc = yaml.safe_load(SECURITY.read_text())["blocklist"]["trackers"]
    r = d["rules"]
    tun, gw, ifc = d["tunnel"], d["gateway"], d["interface"]
    rules = [
        {"tracker": str(r["trackers"]["route"]), "type": "pass", "interface": r["lan_interface"],
         "ipprotocol": "inet", "direction": "in", "quick": "yes", "floating": "yes", "statetype": "keep state",
         "source": {"address": d["hosts"]["alias"]}, "destination": {"address": d["bypass"]["alias"], "not": ""},
         "gateway": gw["name"], "tag": r["tag"], "dnpipe": r["dnpipe"], "pdnpipe": r["pdnpipe"],
         "descr": f"NordVPN: {d['hosts']['alias']} internet traffic via {gw['name']}"},
        {"tracker": str(r["trackers"]["killswitch"]), "type": "block", "interface": ",".join(r["wan_interfaces"]),
         "ipprotocol": "inet", "direction": "out", "quick": "yes", "floating": "yes", "statetype": "keep state",
         "source": {"any": ""}, "destination": {"any": ""}, "tagged": r["tag"], "log": "",
         "descr": f"NordVPN kill switch: drop {r['tag']} traffic on WAN"},
    ]
    return {
        "enable": bool(d["enable"]), "package": d["package"], "tun": tun["name"], "tunnel": tun, "peer": d["peer"],
        "ifname": ifc["name"], "gw": gw["name"],
        "interface": {"descr": ifc["descr"], "if": tun["name"], "enable": "", "spoofmac": "",
                      "ipaddr": ifc["ipaddr"], "subnet": str(ifc["subnet"]), "gateway": gw["name"],
                      "mtu": str(ifc["mtu"]), "mss": str(ifc["mss"])},
        "gateway": {"interface": ifc["name"], "gateway": gw["address"], "name": gw["name"], "weight": "1",
                    "ipprotocol": "inet", "descr": gw["descr"], "monitor": gw["monitor"]},
        "aliases": [
            {"name": d["hosts"]["alias"], "type": "host", "descr": d["hosts"]["descr"],
             "address": " ".join(a["ip"] for a in d["hosts"]["addresses"]),
             "detail": "||".join(a["note"] for a in d["hosts"]["addresses"])},
            {"name": d["bypass"]["alias"], "type": "network", "descr": d["bypass"]["descr"],
             "address": " ".join(d["bypass"]["networks"]),
             "detail": "||".join("local" for _ in d["bypass"]["networks"])},
        ],
        "rules": rules if d["enable"] else [],
        "trackers": [str(r["trackers"]["route"]), str(r["trackers"]["killswitch"])],
        "ioc": [str(ioc["to"]), str(ioc["from"])],
        "flush": [str(x) for x in r.get("flush_state_labels", [])],
    }


def live(want):
    return json.loads(php(READ_PHP % b64({"tun": want["tun"], "ifname": want["ifname"], "gw": want["gw"],
                                          "aliases": [a["name"] for a in want["aliases"]],
                                          "trackers": want["trackers"], "ioc": want["ioc"]})))


def sub(cur, want):
    return all(str(cur.get(k, "")) == str(v) for k, v in want.items()) if cur else False


def wg_diffs(cur, want, pubkey):
    diffs = []
    if not cur["pkg"]:
        diffs.append(f"package: install {want['package']}")
    if cur["wg_enable"] != "on":
        diffs.append(f"wireguard enable: {cur['wg_enable']} -> on")
    t, tw = cur["tunnel"], want["tunnel"]
    if not t or t.get("enabled") != "yes" or str(t.get("listenport")) != str(tw["listenport"]) \
            or str(t.get("mtu")) != str(tw["mtu"]) or t.get("descr") != tw["descr"] or not t.get("privatekey_set") \
            or (pubkey and t.get("publickey") != pubkey):
        diffs.append(f"tunnel {want['tun']}: {'update' if t else 'add'} (private key from Nord API)")
    p, pw = (cur["peers"] or [None])[0], want["peer"]
    rows = (p or {}).get("allowedips", {}).get("row", []) if p else []
    rows = rows if isinstance(rows, list) else [rows]
    if len(cur["peers"]) > 1:
        diffs.append(f"peers on {want['tun']}: {len(cur['peers'])} found, expected 1. Remove the extra ones by hand.")
    if not p or p.get("enabled") != "yes" or p.get("endpoint") != pw["endpoint"] \
            or str(p.get("port")) != str(pw["port"]) or p.get("publickey") != pw["publickey"] \
            or str(p.get("persistentkeepalive")) != str(pw["persistentkeepalive"]) or p.get("descr") != pw["descr"] \
            or [(r.get("address"), str(r.get("mask"))) for r in rows] != [("0.0.0.0", "0")]:
        diffs.append(f"peer {pw['hostname']} ({pw['endpoint']}): {'update' if p else 'add'}")
    return diffs


def net_diffs(cur, want):
    diffs = []
    if cur["if_owner"] not in (None, want["ifname"]):
        raise RuntimeError(f"{want['tun']} is assigned to {cur['if_owner']}, not {want['ifname']}. No changes made.")
    if not sub(cur["interface"], want["interface"]):
        diffs.append(f"interface {want['ifname']} ({want['interface']['descr']}): "
                     f"{'update' if cur['interface'] else 'assign'} {want['tun']} {want['interface']['ipaddr']}/"
                     f"{want['interface']['subnet']}")
    if not sub(cur["gateway"], want["gateway"]):
        diffs.append(f"gateway {want['gw']}: {'update' if cur['gateway'] else 'add'} "
                     f"{want['gateway']['gateway']} monitor {want['gateway']['monitor']}")
    return diffs


def policy_diffs(cur, want):
    diffs = []
    for a in want["aliases"]:
        if not sub((cur["aliases"] or {}).get(a["name"]), {k: v for k, v in a.items() if k != "detail"}):
            diffs.append(f"alias {a['name']}: -> {a['address']}")
    have = {r["tracker"]: r for r in cur["rules"]}
    for r in want["rules"]:
        if not sub(have.get(r["tracker"]), {k: v for k, v in r.items() if k not in ("source", "destination")}) \
                or have[r["tracker"]].get("source") != r["source"] \
                or have[r["tracker"]].get("destination") != r["destination"] or "disabled" in have[r["tracker"]]:
            diffs.append(f"floating rule {r['tracker']}: {'update' if r['tracker'] in have else 'add'} ({r['descr']})")
    if not want["rules"] and cur["rules"]:
        diffs.append(f"floating rules {want['trackers']}: remove (enable: false)")
    idx = sorted(r["_index"] for r in cur["rules"])
    if want["rules"] and cur["rules"] and idx != list(range(cur["lead"], cur["lead"] + len(idx))):
        diffs.append("floating rules: move right after the IOC block rules")
    return diffs


def verify(want):
    for _ in range(12):
        hs = run(["wg", "show", want["tun"], "latest-handshakes"], check=False).split()
        if len(hs) == 2 and hs[1] != "0" and time.time() - int(hs[1]) < 180:
            break
        time.sleep(5)
    else:
        raise RuntimeError(f"No WireGuard handshake on {want['tun']} after 60 s ({hs}). Do not retry.")
    rules = run(["pfctl", "-sr"], check=False)
    nat = run(["pfctl", "-s", "nat"], check=False)
    if want["rules"] and (f"tagged {want['rules'][1]['tagged']}" not in rules or f"id={want['trackers'][0]}" not in rules):
        raise RuntimeError("Route or kill-switch rule is missing from the loaded pf ruleset. Do not retry.")
    if want["tun"] not in nat:
        print(f"WARNING: no outbound NAT line mentions {want['tun']}. Check Firewall, NAT, Outbound.")
    print(f"Verified: handshake {int(time.time()) - int(hs[1])} s ago, pf rules loaded, "
          f"outbound NAT on {want['tun']}: {'yes' if want['tun'] in nat else 'no'}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--recommend", action="store_true")
    args = parser.parse_args()
    try:
        if args.recommend:
            recommend()
            return
        want = desired()
        token = keychain_token()
        if not token:
            msg = f"Keychain item {KEYCHAIN_SERVICE} (account {getpass.getuser()}) not found."
            if args.apply:
                raise RuntimeError(msg + " No changes made.")
            print(f"NOTE: {msg} The plan cannot check the tunnel key.")
        privkey = nord_private_key(token) if token else None
        cur = live(want)
        pubkey = php(PUBKEY_PHP % b64(privkey)) if privkey and cur["pkg"] else None
        diffs = wg_diffs(cur, want, pubkey) + net_diffs(cur, want) + policy_diffs(cur, want)
        for d in diffs:
            print(d)
        if not diffs:
            print("No changes.")
            return
        if not args.apply:
            return
        if not cur["pkg"]:
            print(run(["pkg", "install", "-y", want["package"]], timeout=600).splitlines()[-1])
            cur = live(want)
            if not cur["pkg"]:
                raise RuntimeError(f"{want['package']} is still missing after pkg install. Do not retry.")
            pubkey = php(PUBKEY_PHP % b64(privkey))
        if wg_diffs(cur, want, pubkey):
            t, p = want["tunnel"], want["peer"]
            tidx = next((i for i, x in enumerate(php(WG_INCLUDES + r"""
                foreach (config_get_path("installedpackages/wireguard/tunnels/item", []) as $t) echo $t["name"], PHP_EOL;
                """).splitlines()) if x == want["tun"]), "")
            peer_post = {"index": str(cur["peers"][0]["_index"]) if cur["peers"] else "", "enabled": "yes",
                         "tun": want["tun"], "descr": p["descr"], "endpoint": p["endpoint"], "port": str(p["port"]),
                         "persistentkeepalive": str(p["persistentkeepalive"]), "publickey": p["publickey"],
                         "presharedkey": "", "address0": "0.0.0.0", "address_subnet0": "0", "address_descr0": "all"}
            tunnel_post = {"index": str(tidx), "enabled": "yes", "descr": t["descr"],
                           "listenport": str(t["listenport"]), "privatekey": privkey, "mtu": str(t["mtu"])}
            print(php(WG_WRITE_PHP % b64({"tunnel_post": tunnel_post, "peer_post": peer_post}), timeout=300))
        if net_diffs(live(want), want):
            print(php(NET_WRITE_PHP % b64(want), timeout=300))
        cur = live(want)
        if policy_diffs(cur, want):
            print(php(POLICY_WRITE_PHP % b64(want), timeout=300))
            if want["rules"]:
                for label in want["flush"]:
                    print(run(["pfctl", "-k", "label", "-k", label], check=False) or f"states killed for {label}")
        cur = live(want)
        pubkey = php(PUBKEY_PHP % b64(privkey))
        left = wg_diffs(cur, want, pubkey) + net_diffs(cur, want) + policy_diffs(cur, want)
        if left:
            raise RuntimeError(f"Readback differs after the write: {left}. Do not retry; inspect the live config.")
        verify(want)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\nRead the live pfSense config before retrying.")


if __name__ == "__main__":
    main()
