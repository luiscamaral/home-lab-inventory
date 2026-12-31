#!/usr/bin/env python3
"""
Sync repo-managed NFS exports to the Synology NAS (/etc/exports).

Source of truth: nas/nfs/exports.yml
Apply mechanism: back up live /etc/exports, write the rendered file atomically
                 (0600 root:root), run /usr/sbin/exportfs -ra (auto-restoring
                 the backup if exportfs fails), and verify with showmount -e.

Why a custom script: DSM UI cannot represent subdirectory NFS exports
(/volume2/video/cameras, /volume2/shared/servers) and overwrites /etc/exports.
This follows the scripts/sync-nas-tuning.py convention (dry-run by default,
--apply to push, --rollback to restore the latest backup).

Access: `ssh nas` logs in as an unprivileged admin; reading and writing
/etc/exports and running exportfs need root. The sudo password is read from
macOS Keychain (`nas-sudo-password`, fallback Vault
secret/homelab/nas-sudo-password) and passed to `sudo -S` on stdin — never on
a command line, never printed.

Workflow:
    scripts/sync-nas-exports.py              # dry-run: unified diff vs live
    scripts/sync-nas-exports.py --check      # dry-run, exit 1 on any drift
    scripts/sync-nas-exports.py --apply      # backup, write, exportfs -ra, verify
    scripts/sync-nas-exports.py --rollback   # restore latest backup, exportfs -ra
"""

from __future__ import annotations

import argparse
import difflib
import ipaddress
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

try:
    import yaml
except ModuleNotFoundError:  # pragma: no cover
    yaml = None

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "nas" / "nfs" / "exports.yml"
CONFIG_REL = "nas/nfs/exports.yml"

SSH_TARGET = "nas"
SSH_TIMEOUT = 60
EXPORTFS_BIN = "/usr/sbin/exportfs"
SHOWMOUNT_BIN = "/usr/sbin/showmount"
KEYCHAIN_SERVICE = "nas-sudo-password"
VAULT_PATH = "secret/homelab/nas-sudo-password"

PATH_RE = re.compile(r"^/volume[0-9]+/[A-Za-z0-9_./@-]+$")
OPTIONS_RE = re.compile(r"^[A-Za-z0-9_,=:-]+$")
SSH_NOISE_RE = re.compile(r"^\*\* .*$", re.MULTILINE)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ExportClient:
    host: str
    options: str


@dataclass(frozen=True)
class ExportEntry:
    path: str
    clients: Tuple[ExportClient, ...]


@dataclass(frozen=True)
class Config:
    target_path: str
    exports: Tuple[ExportEntry, ...]


# --------------------------------------------------------------------------
# Config parsing and validation (pure)
# --------------------------------------------------------------------------


def _strip_comment(raw: str) -> str:
    return raw.split("#", 1)[0].strip()


def mini_parse(text: str) -> dict:
    """Fallback parser for exports.yml when PyYAML is not installed."""
    data: dict = {"exports": []}
    current_export: Optional[dict] = None
    current_client: Optional[dict] = None
    in_clients = False

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw)
        if not line or line == "---":
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0:
            if line.startswith("target_path:"):
                data["target_path"] = line.split(":", 1)[1].strip().strip("\"'")
            elif line == "exports:":
                in_clients = False
            else:
                raise ConfigError(f"line {lineno}: unexpected top-level line {line!r}")
        elif indent == 2 and line.startswith("- path:"):
            current_export = {"path": line.split(":", 1)[1].strip().strip("\"'"), "clients": []}
            data["exports"].append(current_export)
            current_client = None
            in_clients = False
        elif indent == 4 and line == "clients:" and current_export is not None:
            in_clients = True
        elif indent == 6 and line.startswith("- host:") and in_clients and current_export is not None:
            current_client = {"host": line.split(":", 1)[1].strip().strip("\"'")}
            current_export["clients"].append(current_client)
        elif indent == 8 and line.startswith("options:") and current_client is not None:
            current_client["options"] = line.split(":", 1)[1].strip().strip("\"'")
        else:
            raise ConfigError(f"line {lineno}: unsupported structure {raw!r}")
    return data


def _validate_host(host: str, ctx: str) -> str:
    if not isinstance(host, str) or not host.strip():
        raise ConfigError(f"{ctx}: host must be a non-empty string")
    host = host.strip()
    try:
        ipaddress.ip_network(host, strict=False)
    except ValueError as exc:
        raise ConfigError(f"{ctx}: invalid IP or CIDR {host!r}") from exc
    return host


def validate(data) -> Config:
    if not isinstance(data, dict):
        raise ConfigError("config must be a mapping")
    unknown = set(data) - {"target_path", "exports"}
    if unknown:
        raise ConfigError(f"unknown top-level keys: {sorted(unknown)}")
    target = data.get("target_path")
    if target != "/etc/exports":
        raise ConfigError("target_path must be '/etc/exports'")

    raw_exports = data.get("exports")
    if not isinstance(raw_exports, list) or not raw_exports:
        raise ConfigError("'exports' must be a non-empty list")

    seen_paths: Set[str] = set()
    entries: List[ExportEntry] = []
    for idx, item in enumerate(raw_exports):
        ctx = f"exports[{idx}]"
        if not isinstance(item, dict):
            raise ConfigError(f"{ctx}: must be a mapping")
        path = item.get("path")
        if not isinstance(path, str) or not PATH_RE.match(path) or ".." in path.split("/"):
            raise ConfigError(f"{ctx}: invalid export path {path!r}")
        if path in seen_paths:
            raise ConfigError(f"{ctx}: duplicate export path {path!r}")
        seen_paths.add(path)

        raw_clients = item.get("clients")
        if not isinstance(raw_clients, list) or not raw_clients:
            raise ConfigError(f"{ctx} ({path}): 'clients' must be a non-empty list")

        seen_hosts: Set[str] = set()
        clients: List[ExportClient] = []
        for cidx, citem in enumerate(raw_clients):
            cctx = f"{ctx}.clients[{cidx}]"
            if not isinstance(citem, dict):
                raise ConfigError(f"{cctx}: must be a mapping")
            host = _validate_host(citem.get("host"), cctx)
            if host in seen_hosts:
                raise ConfigError(f"{cctx}: duplicate client {host!r} for {path}")
            seen_hosts.add(host)
            opts = citem.get("options")
            if not isinstance(opts, str) or not OPTIONS_RE.match(opts):
                raise ConfigError(f"{cctx}: invalid options {opts!r}")
            clients.append(ExportClient(host=host, options=opts))
        entries.append(ExportEntry(path=path, clients=tuple(clients)))

    return Config(target_path=target, exports=tuple(entries))


def load_config_text(text: str) -> Config:
    data = yaml.safe_load(text) if yaml is not None else mini_parse(text)
    return validate(data)


# --------------------------------------------------------------------------
# Rendering and planning (pure)
# --------------------------------------------------------------------------


def render_exports(cfg: Config) -> str:
    lines = [
        "# Managed by home-lab-inventory IaC -- DO NOT EDIT ON THE NAS.",
        f"# Source: {CONFIG_REL}",
        "# Apply:  scripts/sync-nas-exports.py --apply",
    ]
    for entry in cfg.exports:
        specs = "\t".join(f"{c.host}({c.options})" for c in entry.clients)
        lines.append(f"{entry.path}\t{specs}")
    return "\n".join(lines) + "\n"


def normalize_exports_lines(text: str) -> List[str]:
    """Return non-empty, non-comment export lines for semantic drift checks."""
    out: List[str] = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        out.append(raw.rstrip())
    return out


def parse_showmount(text: str) -> Dict[str, Set[str]]:
    """Parse `showmount -e` output into {path: {client, ...}}."""
    out: Dict[str, Set[str]] = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("Export list"):
            continue
        parts = s.split(None, 1)
        if len(parts) != 2:
            continue
        path, clients_str = parts
        out[path] = {c.strip() for c in clients_str.split(",") if c.strip()}
    return out


@dataclass
class Plan:
    status: str  # "up to date" | "UPDATE"
    diff: List[str]
    semantic_diff: List[str]

    @property
    def changes(self) -> int:
        return 0 if self.status == "up to date" else 1


def make_plan(cfg: Config, rendered: str, remote_text: str) -> Plan:
    if remote_text == rendered:
        return Plan("up to date", [], [])
    diff = list(difflib.unified_diff(
        remote_text.splitlines(), rendered.splitlines(),
        fromfile=f"nas:{cfg.target_path}", tofile="rendered", lineterm=""))
    sem_diff = list(difflib.unified_diff(
        normalize_exports_lines(remote_text), normalize_exports_lines(rendered),
        fromfile=f"nas:{cfg.target_path} (entries)", tofile="rendered (entries)", lineterm=""))
    return Plan("UPDATE", diff, sem_diff)


# --------------------------------------------------------------------------
# Remote access
# --------------------------------------------------------------------------

Runner = Callable[..., subprocess.CompletedProcess]


def _clean(stderr: str) -> str:
    return SSH_NOISE_RE.sub("", stderr or "").strip()


def get_sudo_password() -> str:
    """Keychain first, Vault second. Never logged."""
    r = subprocess.run(
        ["security", "find-generic-password", "-w", "-s", KEYCHAIN_SERVICE],
        capture_output=True, text=True, check=False)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.rstrip("\n")
    r = subprocess.run(
        ["vault", "kv", "get", "-field=password", VAULT_PATH],
        capture_output=True, text=True, check=False)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.rstrip("\n")
    sys.exit(f"error: NAS sudo password not found in Keychain "
             f"({KEYCHAIN_SERVICE}) or Vault ({VAULT_PATH})")


class Remote:
    def __init__(self, runner: Runner = subprocess.run,
                 password_fn: Optional[Callable[[], str]] = None):
        self._run = runner
        self._password_fn = password_fn or get_sudo_password
        self._password: Optional[str] = None

    def ssh(self, cmd: str, stdin: Optional[str] = None) -> subprocess.CompletedProcess:
        try:
            return self._run(
                ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes",
                 SSH_TARGET, cmd],
                input=stdin, capture_output=True, text=True,
                check=False, timeout=SSH_TIMEOUT)
        except subprocess.TimeoutExpired:
            sys.exit(f"error: ssh {SSH_TARGET} timed out after {SSH_TIMEOUT}s")

    def sudo(self, cmd: str, stdin_body: Optional[str] = None) -> subprocess.CompletedProcess:
        if self._password is None:
            self._password = self._password_fn()
        payload = self._password + "\n" + (stdin_body or "")
        return self.ssh(f"sudo -S -p '' sh -c {shlex.quote(cmd)}", stdin=payload)

    def read_exports(self, path: str) -> str:
        r = self.sudo(f"cat {shlex.quote(path)}")
        if r.returncode != 0:
            sys.exit(f"error: reading {path} failed: {_clean(r.stderr)}")
        return r.stdout

    def showmount(self) -> Dict[str, Set[str]]:
        r = self.ssh(f"{SHOWMOUNT_BIN} -e 127.0.0.1")
        if r.returncode != 0:
            sys.exit(f"error: showmount failed: {_clean(r.stderr)}")
        return parse_showmount(r.stdout)

    def apply_exports(self, path: str, content: str, backup_path: str) -> None:
        tmp_path = f"{path}.iac-tmp"
        script = (
            f"cp -p {shlex.quote(path)} {shlex.quote(backup_path)} && "
            f"chmod 0600 {shlex.quote(backup_path)} && "
            f"cat > {shlex.quote(tmp_path)} && "
            f"chown root:root {shlex.quote(tmp_path)} && "
            f"chmod 0600 {shlex.quote(tmp_path)} && "
            f"mv -f {shlex.quote(tmp_path)} {shlex.quote(path)} && "
            f"if ! {EXPORTFS_BIN} -ra; then "
            f"  cp -p {shlex.quote(backup_path)} {shlex.quote(path)} && "
            f"  {EXPORTFS_BIN} -ra; "
            f"  exit 1; "
            f"fi"
        )
        r = self.sudo(script, stdin_body=content)
        if r.returncode != 0:
            sys.exit(f"error: applying {path} failed (backup restored if exportfs failed): "
                     f"{_clean(r.stderr)}")

    def rollback_latest(self, path: str) -> str:
        script = (
            f"latest=$(ls -t {shlex.quote(path)}.iac-backup.* 2>/dev/null | head -n 1); "
            f"if [ -z \"$latest\" ]; then echo 'NO_BACKUP' >&2; exit 2; fi; "
            f"cp -p \"$latest\" {shlex.quote(path)} && "
            f"chmod 0600 {shlex.quote(path)} && "
            f"chown root:root {shlex.quote(path)} && "
            f"{EXPORTFS_BIN} -ra && "
            f"echo \"$latest\""
        )
        r = self.sudo(script)
        if r.returncode != 0:
            sys.exit(f"error: rollback failed: {_clean(r.stderr)}")
        return r.stdout.strip()


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


def verify_showmount(cfg: Config, active: Dict[str, Set[str]]) -> bool:
    ok = True
    for entry in cfg.exports:
        live_clients = active.get(entry.path)
        want_clients = {c.host for c in entry.clients}
        if live_clients is None:
            print(f"  VERIFY FAIL missing export {entry.path}")
            ok = False
            continue
        missing = want_clients - live_clients
        extra = live_clients - want_clients
        if missing or extra:
            print(f"  VERIFY FAIL {entry.path}: missing={sorted(missing)} extra={sorted(extra)}")
            ok = False
    return ok


def cmd_sync(cfg: Config, remote: Remote, apply: bool, check: bool) -> int:
    rendered = render_exports(cfg)
    remote_text = remote.read_exports(cfg.target_path)
    plan = make_plan(cfg, rendered, remote_text)

    print(f"  {cfg.target_path}: {plan.status}")
    for line in plan.semantic_diff:
        print(f"    {line}")
    if not plan.semantic_diff and plan.diff:
        print("    (header/formatting update only)")
        for line in plan.diff:
            print(f"    {line}")

    if plan.changes == 0:
        ok = verify_showmount(cfg, remote.showmount())
        if ok:
            print("NAS NFS exports up to date.")
            return 0
        print("Live showmount differs from /etc/exports.")
        return 1

    if not apply:
        print("\n1 file change pending — re-run with --apply.")
        return 1 if check else 0

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = f"{cfg.target_path}.iac-backup.{ts}"
    remote.apply_exports(cfg.target_path, rendered, backup_path)
    print(f"  BACKUP  {backup_path}")
    print(f"  APPLIED {cfg.target_path} and reloaded via exportfs -ra")

    ok = remote.read_exports(cfg.target_path) == rendered
    if not ok:
        print("  VERIFY FAIL /etc/exports content differs from rendered")
    ok = verify_showmount(cfg, remote.showmount()) and ok
    print("Verified." if ok else "Verification FAILED.")
    return 0 if ok else 1


def cmd_rollback(cfg: Config, remote: Remote) -> int:
    restored = remote.rollback_latest(cfg.target_path)
    print(f"  RESTORED {cfg.target_path} from {restored} and reloaded via exportfs -ra")
    return 0


def main(argv: Optional[List[str]] = None, remote: Optional[Remote] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true",
                      help="backup /etc/exports, apply rendered file, reload exportfs, verify")
    mode.add_argument("--check", action="store_true",
                      help="dry-run; exit 1 if anything would change")
    mode.add_argument("--rollback", action="store_true",
                      help="restore latest /etc/exports.iac-backup.* and reload exportfs")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH,
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    try:
        cfg = load_config_text(args.config.read_text())
    except (OSError, ConfigError) as exc:
        sys.exit(f"error: {args.config}: {exc}")

    remote = remote or Remote()
    if args.rollback:
        return cmd_rollback(cfg, remote)
    return cmd_sync(cfg, remote, apply=args.apply, check=args.check)


if __name__ == "__main__":
    sys.exit(main())
