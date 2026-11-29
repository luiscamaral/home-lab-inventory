#!/usr/bin/env python3
"""
Sync the NAS address of the Proxmox NFS mounts.

Source of truth: hosts/proxmox-nfs-storage.json
Applies to:      the `server` of the NFS storages in /etc/pve/storage.cfg and the NFS lines in /etc/fstab.

Modes:

    scripts/sync-proxmox-nfs-storage.py            # dry run. Read-only
    scripts/sync-proxmox-nfs-storage.py --check    # exit 1 if it differs
    scripts/sync-proxmox-nfs-storage.py --apply

--apply:
    1. gate: no vzdump or restore is running, and full-size pings to the new address lose at most 10 percent
    2. back up /etc/fstab and /etc/pve/storage.cfg (to /var/backups on the node)
    3. rewrite the `server` line of each storage in /etc/pve/storage.cfg (`pvesm set` cannot change it), and replace the fstab line
    4. unmount EVERY NAS mount, then mount again. PVE mounts its storages when it uses them
    5. check that each mount shows the new addr= and that the node connects only to the new address
    If a step fails, the old config is restored and mounted again.

THE TRAP (see docs/operations/nfs-mounts.md): a Linux NFS 4.1 client merges mounts of one NAS into one session. All NAS mounts
must be gone before the new address is mounted, or the old connection is reused and addr= still shows the old address.
No guest has a disk on these storages (checked 2026-11-29). Sudo: SUDO_ASKPASS on the node, as in the other sync scripts.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "hosts" / "proxmox-nfs-storage.json"
SSH = ["ssh", "-o", "ConnectTimeout=15", "proxmox"]
SUDO = "SUDO_ASKPASS=$HOME/.config/bin/answer.sh; [ -x $SUDO_ASKPASS ] || SUDO_ASKPASS=$HOME/.config/bin/answer; export SUDO_ASKPASS; sudo -A"


class Fail(Exception):
    pass


def run(cmd: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([*SSH, cmd], capture_output=True, text=True, timeout=timeout, check=False)


def ok(cmd: str, timeout: int = 120) -> str:
    r = run(cmd, timeout)
    if r.returncode != 0:
        raise Fail(f"`{cmd[:80]}` failed: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout


def state(spec: dict) -> dict:
    cfg = ok(f"{SUDO} cat /etc/pve/storage.cfg")
    servers: dict[str, str] = {}
    cur = None
    for line in cfg.splitlines():
        m = re.match(r"^nfs:\s+(\S+)", line)
        if m:
            cur = m.group(1)
        elif re.match(r"^[a-z]+:", line):
            cur = None
        elif cur and line.strip().startswith("server"):
            servers[cur] = line.split()[1]
    mounts = []
    for line in ok("awk '$3 ~ /^nfs/ {print $1, $2, $4}' /proc/mounts").splitlines():
        dev, mp, opts = line.split(None, 2)
        m = re.search(r"(?:^|,)addr=([0-9.]+)", opts)
        mounts.append({"device": dev, "mountpoint": mp, "addr": m.group(1) if m else ""})
    conns = sorted({c.rsplit(":", 1)[0] for c in ok("ss -Htn state established '( dport = :2049 )' | awk '{print $4}'").split()})
    return {"servers": servers, "mounts": mounts, "conns": conns, "fstab": ok("cat /etc/fstab"),
            "busy": int(ok("ps -eo comm | grep -c -E '^(vzdump|qmrestore)$' || true").strip() or 0)}


def report(spec: dict) -> bool:
    st = state(spec)
    new = spec["server"]
    good = True
    print("proxmox:")
    for s in spec["storages"]:
        have = st["servers"].get(s, "missing")
        good &= have == new
        print(f"  storage {s:20} server={have}{'' if have == new else '   <-- not the new address'}")
    for f in spec["fstab"]:
        has = f["line"] in st["fstab"]
        good &= has
        print(f"  fstab   {f['mountpoint']:20} {'matches the source' if has else 'DIFFERS'}")
    for m in st["mounts"]:
        bad = m["addr"] != new
        good &= not bad
        print(f"  mount   {m['mountpoint']:34} addr={m['addr'] or '?'}{'   <-- not the new address' if bad else ''}")
    print(f"  tcp connections to :2049: {', '.join(st['conns']) or 'none'}")
    good &= all(c == new for c in st["conns"])
    print(f"  vzdump or restore running: {st['busy']}")
    return good


def umount_all() -> None:
    for _ in range(4):
        mps = sorted((m.split()[1] for m in ok("awk '$3 ~ /^nfs/ {print $1, $2}' /proc/mounts").splitlines()), key=lambda p: -p.count("/"))
        if not mps:
            return
        for mp in mps:
            run(f"{SUDO} umount {shlex.quote(mp)}")
        time.sleep(3)
    left = ok("awk '$3 ~ /^nfs/ {print $2}' /proc/mounts").split()
    if left:
        raise Fail(f"could not unmount: {', '.join(left)}")


def apply(spec: dict) -> int:
    new = spec["server"]
    st = state(spec)
    if st["busy"]:
        raise Fail("a vzdump or restore is running. Nothing was changed")
    loss = re.search(r"([0-9.]+)% packet loss", ok(f"ping -c 50 -i 0.2 -W 1 -M do -s 1472 {new} | grep 'packet loss'", 120))
    if not loss or float(loss.group(1)) > 10:
        raise Fail(f"ping loss to {new} is {loss.group(1) if loss else '?'}%. Nothing was changed")
    ts = time.strftime("%Y%m%d-%H%M%S")
    ok(f"{SUDO} mkdir -p /var/backups && {SUDO} cp -p /etc/fstab /var/backups/fstab.bak-{ts} && {SUDO} cp -p /etc/pve/storage.cfg /var/backups/storage.cfg.bak-{ts}")
    print(f"  backups: /var/backups/fstab.bak-{ts} and storage.cfg.bak-{ts}")
    try:
        # `pvesm set` refuses to change `server` (a fixed parameter), so the server line is rewritten in storage.cfg.
        cfg = ok(f"{SUDO} cat /etc/pve/storage.cfg")
        out, cur = [], None
        for line in cfg.splitlines():
            m = re.match(r"^nfs:\s+(\S+)", line)
            if m:
                cur = m.group(1)
            elif re.match(r"^[a-z]+:", line):
                cur = None
            elif cur in spec["storages"] and line.strip().startswith("server"):
                line = re.sub(r"server\s+\S+", f"server {new}", line)
            out.append(line)
        w0 = subprocess.run([*SSH, f"{SUDO} tee /etc/pve/storage.cfg >/dev/null"], input="\n".join(out) + "\n", text=True, capture_output=True, check=False)
        if w0.returncode != 0:
            raise Fail(f"writing storage.cfg failed: {w0.stderr.strip()[:150]}")
        fstab = st["fstab"]
        for f in spec["fstab"]:
            fstab = "\n".join(f["line"] if (len(l.split()) >= 3 and l.split()[1] == f["mountpoint"] and l.split()[2].startswith("nfs")) else l for l in fstab.splitlines()) + "\n"
        w = subprocess.run([*SSH, f"{SUDO} tee /etc/fstab.new >/dev/null && {SUDO} chmod 644 /etc/fstab.new && {SUDO} mv /etc/fstab.new /etc/fstab"],
                           input=fstab, text=True, capture_output=True, check=False)
        if w.returncode != 0:
            raise Fail(f"writing /etc/fstab failed: {w.stderr.strip()[:150]}")
        umount_all()
        for f in spec["fstab"]:
            ok(f"{SUDO} mount {shlex.quote(f['mountpoint'])}")
        ok(f"{SUDO} pvesm status >/dev/null", 180)
        time.sleep(5)
        after = state(spec)
        bad = [m["mountpoint"] for m in after["mounts"] if m["addr"] != new]
        if bad or any(c != new for c in after["conns"]) or not after["conns"]:
            raise Fail(f"after the remount: not on {new}: {bad or after['conns']}")
        print(f"  verified: every mount shows addr={new} and the node connects only to {new}")
        return 0
    except Fail as e:
        print(f"  FAILED: {e}\n  ROLLBACK")
        run(f"{SUDO} cp /var/backups/storage.cfg.bak-{ts} /etc/pve/storage.cfg")
        run(f"{SUDO} cp -p /var/backups/fstab.bak-{ts} /etc/fstab")
        try:
            umount_all()
        except Fail:
            pass
        run(f"{SUDO} mount -a -t nfs4")
        run(f"{SUDO} pvesm status >/dev/null", 180)
        return 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    try:
        spec = json.loads(SOURCE.read_text())
        if args.apply:
            return apply(spec)
        good = report(spec)
        return 1 if (args.check and not good) else 0
    except Fail as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
