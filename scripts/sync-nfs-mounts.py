#!/usr/bin/env python3
"""
Sync the repo-managed NFS mounts to the three Docker hosts.

Source of truth: hosts/<host>/etc/nfs-mounts.fstab
Destination:     the NFS lines of /etc/fstab (same mount points are replaced, all other lines stay)

Hosts (all three are reached by IP with the ssh host key stored under the host name):

    dm    dockermaster    192.168.48.44
    ds-1  dockerserver-1  192.168.48.45
    ds-2  dockerserver-2  192.168.48.46

Why a tool: changing the NAS address needs more than an fstab edit. A container keeps the mount it
had when it started, so every container that uses an NFS path must stop before the unmount and
start after the new mount. The first manual run (2026-11-05) and the second (2026-11-29) did this by hand.

Modes:

    scripts/sync-nfs-mounts.py                    # dry run, all hosts. Read-only: fstab diff, live mounts, connections
    scripts/sync-nfs-mounts.py --check            # same, exit 1 if any host differs from the source
    scripts/sync-nfs-mounts.py --host ds-2 --apply

--apply (needs --host, one host at a time):
    1. preflight: ping the new NAS address with full-size frames, record the running containers
    2. back up /etc/fstab to /etc/fstab.bak-<ts> and install the new file
    3. stop every container that uses an NFS path (one `docker stop` call per container)
    4. unmount EVERY NFS mount of the NAS, then mount from the new fstab
    5. check the live state: each managed mount shows the new address in `addr=`, the host has a
       connection to <new>:2049 and none to the old address
    6. start the containers (vault first, then rproxy, then the rest), unseal Vault with
       /usr/local/bin/vault-auto-unseal.sh, wait for health, check that no container still sees the old address
    If step 4 or 5 fails, the script restores the old fstab, remounts the old address and restarts the
    containers. A failure after the containers started exits non-zero and leaves the host as it is.

WHICH CONTAINERS COUNT (found 2026-11-29): any container whose mount namespace holds an NFS mount from the NAS, not
only those that bind a /nfs path. cadvisor and node-exporter bind the whole host filesystem with rslave, so each carries a
copy of the NFS mounts. Linux refuses to unmount a mount while a propagated copy is busy. The first apply on ds-1 failed
for this reason: "could not unmount /nfs/dockermaster". The tool reads /proc/<pid>/mountinfo of every container.

WEDGED CONTAINERS (found 2026-11-29): while the NFS mount stalls, a container with in-flight NFS I/O may not
stop. `docker stop` then fails with "did not receive an exit event". The container can end up with no process in
its cgroup, but its containerd shim still runs, so Docker lists it as running and cannot stop or start it. The tool
detects this (running, no process in the cgroup, twice, 6 s apart), kills that one stale shim, removes its two stale
runtime directories under /run, and lets Docker start it again. These are the steps that repaired nomad_qdrant on
ds-2. The tool never kills a shim while the container still has a process.

THE TRAP (found 2026-11-29): a Linux NFS 4.1 client treats two addresses of one NAS as ONE server. A new mount
to the new address silently reuses the connection of an old mount and shows `addr=<old>` in /proc/mounts. So
the old mounts must all be gone before the new mount, and step 5 proves the new connection exists.
A probe that mounts the new address while the old mounts exist tests the OLD address.

Sudo: SUDO_ASKPASS=$HOME/.config/bin/answer (`sudo -A`), as in scripts/sync-docker-daemon.py.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOSTS_DIR = REPO_ROOT / "hosts"
FSTAB = "/etc/fstab"
NFS_PORT = 2049
OLD_ADDRS = ("192.168.2.50", "tnas")  # any device that starts with one of these is the old address
SUDO = "SUDO_ASKPASS=$HOME/.config/bin/answer sudo -A"
UNSEAL = "/usr/local/bin/vault-auto-unseal.sh"

PING_COUNT = 50
PING_MAX_LOSS_PCT = 10.0
UMOUNT_TRIES = 4
HEALTH_WAIT_S = 300
STOP_TIMEOUT_S = 25
STOP_RETRY_S = 180  # after `docker stop` fails: how long to wait for the process to leave
NFS_PROBE_MAX_S = 20  # preflight: a stat on the NFS mount must answer within this time


@dataclass(frozen=True)
class Host:
    key: str
    name: str  # directory under hosts/ and the ssh host key alias
    ip: str


HOSTS: dict[str, Host] = {
    "dm": Host("dm", "dockermaster", "192.168.48.44"),
    "ds-1": Host("ds-1", "dockerserver-1", "192.168.48.45"),
    "ds-2": Host("ds-2", "dockerserver-2", "192.168.48.46"),
}


class Fail(Exception):
    pass


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- ssh


def ssh_run(host: Host, cmd: str, stdin: str | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            "ssh", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=yes", "-o", f"HostKeyAlias={host.name}",
            "-o", "ControlMaster=auto", "-o", "ControlPath=/tmp/ssh-cm-%C", "-o", "ControlPersist=600",
            f"lamaral@{host.ip}", cmd,
        ],
        input=stdin, capture_output=True, text=True, check=False, timeout=timeout,
    )


def ssh_ok(host: Host, cmd: str, stdin: str | None = None, timeout: int = 180) -> str:
    r = ssh_run(host, cmd, stdin=stdin, timeout=timeout)
    if r.returncode != 0:
        raise Fail(f"{host.name}: `{cmd[:90]}` failed (rc={r.returncode}): {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


# ------------------------------------------------------------------ source and fstab


def source_lines(host: Host) -> list[tuple[str, str, str]]:
    """The managed lines: (device, mountpoint, full line)."""
    path = HOSTS_DIR / host.name / "etc" / "nfs-mounts.fstab"
    out = []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        f = line.split()
        if len(f) < 4 or f[2] not in ("nfs", "nfs4"):
            raise Fail(f"{path}: not an NFS fstab line: {raw!r}")
        out.append((f[0], f[1], raw.rstrip()))
    if not out:
        raise Fail(f"{path}: no managed lines")
    return out


def new_server(host: Host) -> str:
    servers = {d.split(":", 1)[0] for d, _, _ in source_lines(host)}
    if len(servers) != 1:
        raise Fail(f"{host.name}: the source uses more than one NAS address: {sorted(servers)}")
    return servers.pop()


def render_fstab(live: str, host: Host) -> str:
    """Replace the NFS lines of the managed mount points. Keep every other line, in order."""
    managed = {mp: line for _, mp, line in source_lines(host)}
    done: set[str] = set()
    out: list[str] = []
    for raw in live.splitlines():
        f = raw.split()
        if f and not raw.lstrip().startswith("#") and len(f) >= 3 and f[2] in ("nfs", "nfs4") and f[1] in managed:
            if f[1] not in done:
                out.append(managed[f[1]])
                done.add(f[1])
            continue  # a duplicate line for the same mount point is dropped
        out.append(raw)
    for mp, line in managed.items():
        if mp not in done:
            out.append(line)
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------ live state


def live_mounts(host: Host) -> list[dict]:
    txt = ssh_ok(host, "awk '$3 ~ /^nfs/ {print $1, $2, $3, $4}' /proc/mounts")
    out = []
    for line in txt.splitlines():
        dev, mp, fs, opts = line.split(None, 3)
        m = re.search(r"(?:^|,)addr=([0-9.]+)", opts)
        out.append({"device": dev, "mountpoint": mp, "fstype": fs, "addr": m.group(1) if m else "", "hard": ",hard," in f",{opts},"})
    return out


def live_connections(host: Host) -> list[str]:
    txt = ssh_ok(host, f"ss -Htn state established '( dport = :{NFS_PORT} )' | awk '{{print $4}}'")
    return sorted(set(txt.split()))


def nfs_containers(host: Host) -> list[str]:
    """Running containers that use an NFS path: a bind from /nfs/ or a volume whose device is under /nfs/."""
    ids = ssh_ok(host, "docker ps -q").split()
    if not ids:
        return []
    insp = json.loads(ssh_ok(host, "docker inspect " + " ".join(ids)))
    vols = {}
    vnames = ssh_ok(host, "docker volume ls -q").split()
    if vnames:
        for v in json.loads(ssh_ok(host, "docker volume inspect " + " ".join(vnames))):
            vols[v["Name"]] = (v.get("Options") or {})
    names = []
    for c in insp:
        uses = False
        for m in c.get("Mounts") or []:
            if m.get("Type") == "bind" and str(m.get("Source", "")).startswith("/nfs/"):
                uses = True
            elif m.get("Type") == "volume":
                o = vols.get(m.get("Name", ""), {})
                if str(o.get("device", "")).startswith("/nfs/"):
                    uses = True
        if uses:
            names.append(c["Name"].lstrip("/"))
    return sorted(set(names) | set(namespace_holders(host)))


def namespace_holders(host: Host) -> list[str]:
    """Running containers whose mount namespace holds an NFS mount. This includes monitors that bind `/` with rslave."""
    script = (
        "docker ps --format '{{.Names}}' | while read n; do "
        "p=$(docker inspect -f '{{.State.Pid}}' \"$n\" 2>/dev/null); [ -n \"$p\" ] && [ \"$p\" != 0 ] || continue; "
        f"c=$({SUDO} grep -c -E ' - nfs4? ' /proc/$p/mountinfo 2>/dev/null); "
        "[ \"${c:-0}\" -gt 0 ] && echo \"$n\"; done; true"
    )
    return sorted(ssh_ok(host, "bash -s", stdin=script).split())


def start_order(names: list[str]) -> list[str]:
    def rank(n: str) -> int:
        if re.fullmatch(r"vault(-\d+)?", n):
            return 0
        if n.startswith("rproxy"):
            return 1
        return 2
    return sorted(names, key=lambda n: (rank(n), n))


def stall_count(host: Host, minutes: int = 10) -> str:
    r = ssh_run(host, f"{SUDO} journalctl -k --since '-{minutes}min' --no-pager -q 2>/dev/null | grep -c 'nfs: server'")
    return r.stdout.strip() or "n/a"


# ---------------------------------------------------------------------------- report


def report(host: Host) -> bool:
    """Print the state. Return True when the host matches the source."""
    srv = new_server(host)
    live_fstab = ssh_ok(host, f"cat {FSTAB}")
    want = render_fstab(live_fstab, host)
    diff = list(difflib.unified_diff(live_fstab.splitlines(), want.splitlines(), "live fstab", "source", lineterm=""))
    mounts = live_mounts(host)
    conns = live_connections(host)
    ctrs = nfs_containers(host)
    ok = not diff
    log(f"{host.key} ({host.name}, {host.ip}):")
    log(f"  fstab: {'matches the source' if not diff else 'DIFFERS'}")
    for d in diff:
        log(f"    {d}")
    for m in mounts:
        bad = not (m["device"].startswith(srv + ":") and m["addr"] == srv)
        ok = ok and not bad
        log(f"  mount {m['mountpoint']:34} server={m['addr'] or '?':15} hard={'yes' if m['hard'] else 'NO '} device={m['device'].split(':')[0]}"
            f"{'   <-- not the new address' if bad else ''}")
    peers = sorted({c.rsplit(':', 1)[0] for c in conns})
    log(f"  tcp connections to :{NFS_PORT}: {len(conns)} to {', '.join(peers) or 'none'}")
    if any(p != srv for p in peers):
        ok = False
    log(f"  containers using NFS paths ({len(ctrs)}): {', '.join(ctrs) or 'none'}")
    log(f"  kernel 'nfs: server' messages, last 10 min: {stall_count(host)}")
    return ok


# ----------------------------------------------------------------------------- apply


def ping_loss(host: Host, ip: str) -> float:
    out = ssh_ok(host, f"ping -c {PING_COUNT} -i 0.2 -W 1 -M do -s 1472 {ip} | grep 'packet loss'", timeout=120)
    m = re.search(r"([0-9.]+)% packet loss", out)
    if not m:
        raise Fail(f"{host.name}: cannot read the ping result: {out.strip()}")
    return float(m.group(1))


def container_id(host: Host, name: str) -> str:
    cid = ssh_ok(host, f"docker inspect -f '{{{{.Id}}}}' {shlex.quote(name)}").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", cid):
        raise Fail(f"{host.name}: unexpected container id for {name}: {cid!r}")
    return cid


def container_running(host: Host, name: str) -> bool:
    return ssh_run(host, f"docker inspect -f '{{{{.State.Running}}}}' {shlex.quote(name)}").stdout.strip() == "true"


def cgroup_procs(host: Host, cid: str) -> int:
    r = ssh_run(host, f"{SUDO} cat /sys/fs/cgroup/system.slice/docker-{cid}.scope/cgroup.procs 2>/dev/null | wc -l")
    return int(r.stdout.strip() or 0)


def is_wedged(host: Host, name: str) -> bool:
    """Docker says running, but no process is left in the cgroup. Checked twice, 6 s apart."""
    if not container_running(host, name):
        return False
    cid = container_id(host, name)
    if cgroup_procs(host, cid) != 0:
        return False
    time.sleep(6)
    return container_running(host, name) and cgroup_procs(host, cid) == 0


def clear_stale_runtime_dirs(host: Host, cid: str) -> None:
    for d in (f"/run/containerd/io.containerd.runtime.v2.task/moby/{cid}", f"/run/docker/runtime-runc/moby/{cid}"):
        ssh_run(host, f"{SUDO} test -e {d} && {SUDO} rm -rf {d}")


def heal_wedged(host: Host, name: str) -> None:
    """Kill the stale shim of a container that has no process left, and clear its runtime state."""
    cid = container_id(host, name)
    if cgroup_procs(host, cid) != 0:
        raise Fail(f"{host.name}: {name} still has a process. Not touching its shim")
    pids = ssh_run(host, f"ps -eo pid,cmd | grep containerd-shim-runc-v2 | grep {cid[:20]} | grep -v grep | awk '{{print $1}}'").stdout.split()
    for p in pids:
        ssh_run(host, f"{SUDO} kill -9 {int(p)}")
    log(f"    healing wedged container {name}: killed shim {','.join(pids) or 'none found'}")
    for _ in range(12):
        if not container_running(host, name):
            break
        time.sleep(5)
    clear_stale_runtime_dirs(host, cid)


def nfs_probe_seconds(host: Host) -> float:
    t0 = time.time()
    ssh_run(host, "timeout 60 stat /nfs/dockermaster/docker >/dev/null 2>&1", timeout=90)
    return time.time() - t0


def stop_containers(host: Host, names: list[str]) -> None:
    for n in reversed(start_order(names)):
        r = ssh_run(host, f"docker stop -t {STOP_TIMEOUT_S} {shlex.quote(n)}", timeout=STOP_TIMEOUT_S + 90)
        if r.returncode == 0:
            log(f"    stop {n}: ok")
            continue
        log(f"    stop {n}: rc={r.returncode} {(r.stderr or '').strip()[:90]}. Waiting for it to leave (up to {STOP_RETRY_S}s)")
        deadline = time.time() + STOP_RETRY_S
        while time.time() < deadline:
            if not container_running(host, n):
                log(f"    stop {n}: stopped after waiting")
                break
            if is_wedged(host, n):
                heal_wedged(host, n)
                log(f"    stop {n}: healed. Docker now reports it as stopped: {not container_running(host, n)}")
                break
            time.sleep(10)
        else:
            raise Fail(f"{host.name}: container {n} would not stop within {STOP_RETRY_S}s")


def start_containers(host: Host, names: list[str]) -> None:
    for n in start_order(names):
        if is_wedged(host, n):
            heal_wedged(host, n)
        if container_running(host, n):
            log(f"    start {n}: already running")
            continue
        r = ssh_run(host, f"docker start {shlex.quote(n)}")
        err = (r.stderr or "").strip()
        if r.returncode != 0 and ("file exists" in err or "already exists" in err):
            clear_stale_runtime_dirs(host, container_id(host, n))
            r = ssh_run(host, f"docker start {shlex.quote(n)}")
            err = (r.stderr or "").strip()
        log(f"    start {n}: {'ok' if r.returncode == 0 else 'rc=' + str(r.returncode) + ' ' + err[:120]}")
        time.sleep(4)


def umount_all_nas(host: Host) -> None:
    """Unmount every NFS mount (deepest first). Retry a busy mount a few times and log why it failed."""
    last: dict[str, str] = {}
    for _ in range(UMOUNT_TRIES):
        mounts = sorted((m["mountpoint"] for m in live_mounts(host)), key=lambda p: -p.count("/"))
        if not mounts:
            return
        for mp in mounts:
            r = ssh_run(host, f"{SUDO} umount {shlex.quote(mp)}", timeout=120)
            if r.returncode != 0:
                last[mp] = (r.stderr or r.stdout).strip()[:160]
        time.sleep(3)
    left = [m["mountpoint"] for m in live_mounts(host)]
    if left:
        for mp in left:
            log(f"    umount {mp}: {last.get(mp, 'no error text')}")
        holders = ssh_run(host, f"{SUDO} fuser -vm {shlex.quote(left[0])} 2>&1 | head -8").stdout.strip()
        if holders:
            log("    fuser says:\n      " + holders.replace("\n", "\n      "))
        raise Fail(f"{host.name}: could not unmount: {', '.join(left)}")


def mount_managed(host: Host, mountpoints: list[str] | None = None) -> None:
    targets = source_lines(host) if mountpoints is None else [
        (dev, mp, line) for dev, mp, line in source_lines(host) if mp in mountpoints
    ]
    for _, mp, _ in targets:
        r = ssh_run(host, f"{SUDO} mount {shlex.quote(mp)}", timeout=120)
        if r.returncode != 0:
            raise Fail(f"{host.name}: mount {mp} failed: {(r.stderr or r.stdout).strip()[:200]}")


def verify_new_mounts(host: Host, srv: str) -> None:
    mounts = {m["mountpoint"]: m for m in live_mounts(host)}
    for _, mp, _ in source_lines(host):
        m = mounts.get(mp)
        if not m:
            raise Fail(f"{host.name}: {mp} is not mounted")
        if not (m["device"].startswith(srv + ":") and m["addr"] == srv and m["hard"]):
            raise Fail(f"{host.name}: {mp} is on {m['addr']!r} (hard={m['hard']}), want {srv} with hard")
    peers = {c.rsplit(":", 1)[0] for c in live_connections(host)}
    if srv not in peers:
        raise Fail(f"{host.name}: no TCP connection to {srv}:{NFS_PORT} after the mount")
    old = {p for p in peers if p != srv}
    if old:
        raise Fail(f"{host.name}: still connected to the old address {sorted(old)}. Some mount still uses it")


def wait_healthy(host: Host, names: list[str]) -> list[str]:
    deadline = time.time() + HEALTH_WAIT_S
    bad: list[str] = []
    while time.time() < deadline:
        bad = []
        for n in names:
            r = ssh_run(host, f"docker inspect -f '{{{{.State.Status}}}} {{{{if .State.Health}}}}{{{{.State.Health.Status}}}}{{{{end}}}}' {shlex.quote(n)}")
            st = r.stdout.strip().split()
            if not st or st[0] != "running" or (len(st) > 1 and st[1] in ("unhealthy",)):
                bad.append(f"{n} ({' '.join(st) or 'missing'})")
            elif len(st) > 1 and st[1] == "starting":
                bad.append(f"{n} (starting)")
        if not bad:
            return []
        time.sleep(10)
    return bad


def containers_see_old_address(host: Host, names: list[str]) -> list[str]:
    script = (
        "for n in " + " ".join(shlex.quote(n) for n in names) + "; do "
        "p=$(docker inspect -f '{{.State.Pid}}' \"$n\" 2>/dev/null); [ -n \"$p\" ] && [ \"$p\" != 0 ] || continue; "
        f"c=$({SUDO} grep -c -E '(tnas|192\\.168\\.2\\.50):' /proc/$p/mountinfo 2>/dev/null); "
        "[ \"${c:-0}\" -gt 0 ] && echo \"$n\"; done; true"
    )
    return ssh_ok(host, "bash -s", stdin=script).split()


def restore_old(host: Host, backup: str, names: list[str]) -> None:
    log("  ROLLBACK: restoring the old fstab, remounting, restarting containers")
    ssh_run(host, f"{SUDO} cp -p {shlex.quote(backup)} {FSTAB}")
    try:
        umount_all_nas(host)
    except Fail as e:
        log(f"    rollback unmount: {e}")
    for mp in ("/nfs/dockermaster", "/nfs/calibre"):
        ssh_run(host, f"{SUDO} mount {mp}", timeout=120)
    start_containers(host, names)
    if any(re.fullmatch(r"vault(-\d+)?", n) for n in names):
        r = ssh_run(host, f"{SUDO} {UNSEAL}", timeout=240)
        log(f"    vault unseal script after the rollback: rc={r.returncode}")


def apply_host(host: Host) -> int:
    srv = new_server(host)
    log(f"{host.key}: apply, new NAS address {srv}")
    loss = ping_loss(host, srv)
    log(f"  preflight: full-size ping loss to {srv}: {loss:.0f}%")
    if loss > PING_MAX_LOSS_PCT:
        raise Fail(f"{host.name}: ping loss to {srv} is {loss:.0f}% (limit {PING_MAX_LOSS_PCT:.0f}%). Nothing was changed")
    probe = nfs_probe_seconds(host)
    log(f"  preflight: a stat on /nfs/dockermaster answered in {probe:.1f}s")
    if probe > NFS_PROBE_MAX_S:
        raise Fail(f"{host.name}: the NFS mount answers too slowly ({probe:.0f}s, limit {NFS_PROBE_MAX_S}s). Nothing was changed")
    names = nfs_containers(host)
    log(f"  containers to restart ({len(names)}): {', '.join(start_order(names))}")
    live_fstab = ssh_ok(host, f"cat {FSTAB}")
    want = render_fstab(live_fstab, host)
    if want == live_fstab and all(m["addr"] == srv for m in live_mounts(host)):
        log("  already on the new address. Nothing to do")
        return 0
    ts = time.strftime("%Y%m%d-%H%M%S")
    backup = f"{FSTAB}.bak-{ts}"

    # Additive change: every mountpoint already in fstab is healthy on the
    # desired NAS address, and the source only adds new mountpoints. Existing
    # containers do not hold the new paths, so mount only the additions and do
    # not stop running containers.
    source = source_lines(host)
    mounts_by_mp = {m["mountpoint"]: m for m in live_mounts(host)}
    missing = [mp for _, mp, _ in source if mp not in mounts_by_mp]
    existing = [(dev, mp, line) for dev, mp, line in source if mp in mounts_by_mp]
    existing_ok = all(
        mounts_by_mp[mp]["device"].startswith(srv + ":")
        and mounts_by_mp[mp]["addr"] == srv
        and mounts_by_mp[mp]["hard"]
        for _, mp, _ in existing
    )
    if missing and existing_ok:
        log(f"  additive change: mounting new paths only ({', '.join(missing)}); running containers stay up")
        ssh_ok(host, f"{SUDO} cp -p {FSTAB} {backup}")
        ssh_ok(host, f"{SUDO} tee {FSTAB}.new >/dev/null && {SUDO} chmod 644 {FSTAB}.new && {SUDO} chown root:root {FSTAB}.new && {SUDO} mv {FSTAB}.new {FSTAB}", stdin=want)
        log(f"  fstab installed (backup {backup})")
        try:
            for mp in missing:
                ssh_ok(host, f"{SUDO} install -d -o root -g root -m 0755 {shlex.quote(mp)}")
            mount_managed(host, mountpoints=missing)
            verify_new_mounts(host, srv)
        except Fail as e:
            log(f"  FAILED mounting additions: {e}. Restoring fstab")
            ssh_run(host, f"{SUDO} cp -p {backup} {FSTAB}")
            for mp in missing:
                ssh_run(host, f"{SUDO} umount {shlex.quote(mp)} 2>/dev/null || true")
            raise
        log("  verified: new mounts are active; existing mounts and containers were not touched")
        return 0

    ssh_ok(host, f"{SUDO} cp -p {FSTAB} {backup}")
    ssh_ok(host, f"{SUDO} tee {FSTAB}.new >/dev/null && {SUDO} chmod 644 {FSTAB}.new && {SUDO} chown root:root {FSTAB}.new && {SUDO} mv {FSTAB}.new {FSTAB}", stdin=want)
    log(f"  fstab installed (backup {backup})")
    started = False
    try:
        log("  stopping containers")
        stop_containers(host, names)
        log("  unmounting every NFS mount of the NAS")
        umount_all_nas(host)
        log("  mounting from the new fstab")
        mount_managed(host)
        verify_new_mounts(host, srv)
        log(f"  verified: mounts show addr={srv}, hard, one connection to {srv}:{NFS_PORT}, none to the old address")
    except Fail as e:
        log(f"  FAILED before the containers started: {e}")
        restore_old(host, backup, names)
        return 2
    log("  starting containers")
    started = True
    start_containers(host, names)
    if any(re.fullmatch(r"vault(-\d+)?", n) for n in names):
        r = ssh_run(host, f"{SUDO} {UNSEAL}", timeout=240)
        log(f"  vault unseal script: rc={r.returncode}")
    bad = wait_healthy(host, names)
    old_users = containers_see_old_address(host, names)
    log(f"  health: {'all restarted containers are up and healthy' if not bad else 'NOT READY: ' + ', '.join(bad)}")
    log(f"  containers that still see the old address: {', '.join(old_users) or 'none'}")
    log(f"  next: restart portainer-agent only if dockerd was restarted (it was not)")
    if bad or old_users:
        return 2
    return 0 if started else 2


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync NFS mounts", formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", choices=sorted(HOSTS), help="one host (required with --apply)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true", help="exit 1 if a host differs from the source")
    args = ap.parse_args()
    if args.apply and not args.host:
        ap.error("--apply needs --host (one host at a time)")
    try:
        hosts = [HOSTS[args.host]] if args.host else list(HOSTS.values())
        if args.apply:
            return apply_host(hosts[0])
        results = [report(h) for h in hosts]
        if not all(results):
            log("Some hosts differ from the source. Run with --host <host> --apply to fix.")
        return 1 if (args.check and not all(results)) else 0
    except Fail as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
