#!/usr/bin/env python3
"""
Deploy the rffmpeg wrapper and Jellyfin settings to the Synology NAS.

Source of truth:
  nas/jellyfin-rffmpeg/rffmpeg      (upstream rffmpeg + small local patch)
  nas/jellyfin-rffmpeg/rffmpeg.yml  (deployed to /etc/rffmpeg/rffmpeg.yml)

Also updates, with backups under /volume2/@apphome/jellyfin/backup:
  /var/packages/jellyfin/scripts/service-setup (TMPDIR and --ffmpeg)
  /volume2/@appdata/jellyfin/config/encoding.xml (TranscodingTempPath)

The private SSH key is read from Vault secret/homelab/jellyfin-rffmpeg and
installed in the sc-jellyfin home directory (not exported over NFS).

Workflow:
    scripts/sync-nas-jellyfin-rffmpeg.py             # dry run
    scripts/sync-nas-jellyfin-rffmpeg.py --check     # dry run, exit 1 on drift
    scripts/sync-nas-jellyfin-rffmpeg.py --apply     # install, restart Jellyfin
    scripts/sync-nas-jellyfin-rffmpeg.py --revert    # restore backups, restart
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree
from typing import Callable, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "nas" / "jellyfin-rffmpeg"
RFFMPEG_SRC = SRC_DIR / "rffmpeg"
CONFIG_SRC = SRC_DIR / "rffmpeg.yml"
TRICKPLAY_SRC = SRC_DIR / "trickplay.yml"

SSH_TARGET = "nas"
SSH_TIMEOUT = 120
SYNOPKG_BIN = "/usr/syno/bin/synopkg"
KEYCHAIN_SERVICE = "nas-sudo-password"
VAULT_PATH = "secret/homelab/jellyfin-rffmpeg"
VAULT_ADDR = "http://192.168.59.25:8200"

HOME_DIR = "/volume2/@apphome/jellyfin"
VENV_DIR = f"{HOME_DIR}/venv-ffmpeg"
VENV_PYTHON = f"{VENV_DIR}/bin/python3"
BIN_DIR = f"{HOME_DIR}/bin"
RFFMPEG_BIN = f"{BIN_DIR}/rffmpeg"
FFMPEG_LINK = f"{BIN_DIR}/ffmpeg"
FFPROBE_LINK = f"{BIN_DIR}/ffprobe"
STATE_DIR = f"{HOME_DIR}/rffmpeg-state"
SSH_DIR = f"{HOME_DIR}/.ssh"
KEY_PATH = f"{SSH_DIR}/rffmpeg_id_ed25519"
BACKUP_DIR = f"{HOME_DIR}/backup"
SERVICE_BACKUP = f"{BACKUP_DIR}/service-setup.orig"
ENCODING_BACKUP = f"{BACKUP_DIR}/encoding.xml.orig"
SYSTEM_BACKUP = f"{BACKUP_DIR}/system.xml.orig"

SHARED_ROOT = "/volume2/servers/dockermaster/jellyfin-rffmpeg"
TMP_DIR = f"{SHARED_ROOT}/tmp"
TRANSCODE_DIR = f"{SHARED_ROOT}/transcodes"

CONFIG_REMOTE = "/etc/rffmpeg/rffmpeg.yml"
SERVICE_SETUP = "/var/packages/jellyfin/scripts/service-setup"
ENCODING_XML = "/volume2/@appdata/jellyfin/config/encoding.xml"
SYSTEM_XML = "/volume2/@appdata/jellyfin/config/system.xml"

MARKER = "# Managed by home-lab-inventory IaC (nas/jellyfin-rffmpeg)"
WORKER_HOST = "192.168.48.45"
WORKER_NAME = "dockerserver-1"
RFFMPEG_PACKAGES = ("click==8.1.7", "PyYAML==6.0.2")

SSH_NOISE_RE = re.compile(r"^\*\* .*$", re.MULTILINE)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Plan:
    items: List[str]

    @property
    def changes(self) -> int:
        return len(self.items)


# --------------------------------------------------------------------------
# Rendering (pure)
# --------------------------------------------------------------------------


def render_rffmpeg_script(content: str) -> str:
    lines = content.splitlines(keepends=True)
    if not lines:
        raise ConfigError("rffmpeg source is empty")
    lines[0] = f"#!{VENV_PYTHON}\n"
    return "".join(lines)


def render_service_setup(content: str) -> str:
    new = content
    new = re.sub(r"^TMPDIR=.*$", f"TMPDIR={TMP_DIR}", new, count=1, flags=re.M)
    new = new.replace("--ffmpeg /var/packages/ffmpeg8/target/bin/ffmpeg", f"--ffmpeg {FFMPEG_LINK}")
    if f"--ffmpeg {FFMPEG_LINK}" not in new:
        raise ConfigError("service-setup does not contain the expected --ffmpeg flag")
    if "TMPDIR=" not in new:
        raise ConfigError("service-setup does not contain a TMPDIR assignment")
    if MARKER not in new:
        header = "### Generic variables and functions\n"
        if header in new:
            new = new.replace(header, f"{MARKER}\n{header}", 1)
        else:
            new = f"{MARKER}\n{new}"
    return new


def render_encoding_xml(content: str) -> str:
    element = f"<TranscodingTempPath>{TRANSCODE_DIR}</TranscodingTempPath>"
    if re.search(r"<TranscodingTempPath>.*?</TranscodingTempPath>", content):
        return re.sub(r"<TranscodingTempPath>.*?</TranscodingTempPath>", element, content, count=1)
    line_re = re.search(r"^(\s*)<EncodingThreadCount>.*?</EncodingThreadCount>\s*$", content, re.M)
    if not line_re:
        raise ConfigError("encoding.xml does not contain EncodingThreadCount")
    insert_at = line_re.end()
    return content[:insert_at] + f"\n  {element}" + content[insert_at:]


PRIORITIES = ("Idle", "BelowNormal", "Normal", "AboveNormal", "High", "RealTime")


def load_trickplay_config(text: str) -> tuple[int, str, int]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line == "---":
            continue
        if ":" not in line:
            raise ConfigError(f"trickplay config line has no colon: {raw!r}")
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip("\"'")
    try:
        threads = int(values["process_threads"])
    except (KeyError, ValueError) as exc:
        raise ConfigError("trickplay process_threads must be an integer") from exc
    if not 1 <= threads <= 16:
        raise ConfigError("trickplay process_threads must be between 1 and 16")
    priority = values.get("process_priority")
    if priority not in PRIORITIES:
        raise ConfigError(f"invalid trickplay process_priority {priority!r}")
    try:
        timeout_ms = int(values["image_extraction_timeout_ms"])
    except (KeyError, ValueError) as exc:
        raise ConfigError("image_extraction_timeout_ms must be an integer") from exc
    if not 0 <= timeout_ms <= 2_147_483_647:
        raise ConfigError("image_extraction_timeout_ms must fit a nonnegative Int32")
    return threads, priority, timeout_ms


def render_system_xml(content: str, threads: int, priority: str, timeout_ms: Optional[int] = None) -> str:
    new = re.sub(r"<ProcessThreads>.*?</ProcessThreads>", f"<ProcessThreads>{threads}</ProcessThreads>", content, count=1)
    new = re.sub(r"<ProcessPriority>.*?</ProcessPriority>", f"<ProcessPriority>{priority}</ProcessPriority>", new, count=1)
    if f"<ProcessThreads>{threads}</ProcessThreads>" not in new:
        raise ConfigError("system.xml does not contain ProcessThreads")
    if f"<ProcessPriority>{priority}</ProcessPriority>" not in new:
        raise ConfigError("system.xml does not contain ProcessPriority")
    if timeout_ms is None:
        return new
    tag = "ImageExtractionTimeoutMs"
    root = ElementTree.fromstring(new)
    if len(root.findall(f".//{tag}")) != 1 or root.find(tag) is None:
        raise ConfigError(f"system.xml must contain one top-level {tag}")
    result, count = re.subn(rf"<{tag}>\s*\d+\s*</{tag}>", f"<{tag}>{timeout_ms}</{tag}>", new)
    if count != 1:
        raise ConfigError(f"system.xml does not contain a numeric {tag}")
    return result


def extract_trickplay_values(content: str) -> tuple[Optional[int], Optional[str]]:
    threads_match = re.search(r"<ProcessThreads>(\d+)</ProcessThreads>", content)
    priority_match = re.search(r"<ProcessPriority>([^<]+)</ProcessPriority>", content)
    return (
        int(threads_match.group(1)) if threads_match else None,
        priority_match.group(1) if priority_match else None,
    )


def validate_private_key(text: str) -> str:
    if "BEGIN OPENSSH PRIVATE KEY" not in text or "END OPENSSH PRIVATE KEY" not in text:
        raise ConfigError("Vault ssh_private_key is not an OpenSSH private key")
    normalized = text if text.endswith("\n") else text + "\n"
    return normalized


# --------------------------------------------------------------------------
# Remote access
# --------------------------------------------------------------------------

Runner = Callable[..., subprocess.CompletedProcess]


def _clean(stderr: str) -> str:
    return SSH_NOISE_RE.sub("", stderr or "").strip()


def get_sudo_password() -> str:
    r = subprocess.run(
        ["security", "find-generic-password", "-w", "-s", KEYCHAIN_SERVICE],
        capture_output=True, text=True, check=False)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.rstrip("\n")
    r = subprocess.run(
        ["vault", "kv", "get", "-field=password", "secret/homelab/nas-sudo-password"],
        capture_output=True, text=True, check=False)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.rstrip("\n")
    sys.exit(f"error: NAS sudo password not found in Keychain ({KEYCHAIN_SERVICE})")


def get_vault_token() -> str:
    r = subprocess.run(
        ["security", "find-generic-password", "-w", "-s", "vault-root-token"],
        capture_output=True, text=True, check=False)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    token = os.environ.get("VAULT_TOKEN", "")
    if token:
        return token
    sys.exit("error: Vault token not found in Keychain (vault-root-token) or VAULT_TOKEN")


def get_private_key() -> str:
    env = dict(os.environ)
    env["VAULT_ADDR"] = os.environ.get("VAULT_ADDR", VAULT_ADDR)
    env["VAULT_TOKEN"] = get_vault_token()
    r = subprocess.run(
        ["vault", "kv", "get", "-field=ssh_private_key", VAULT_PATH],
        capture_output=True, text=True, check=False, env=env)
    if r.returncode != 0:
        sys.exit(f"error: reading {VAULT_PATH} failed: {_clean(r.stderr)}")
    return validate_private_key(r.stdout)


class Remote:
    def __init__(self, runner: Runner = subprocess.run,
                 password_fn: Optional[Callable[[], str]] = None):
        self._run = runner
        self._password_fn = password_fn or get_sudo_password
        self._password: Optional[str] = None

    def ssh(self, cmd: str, stdin: Optional[str] = None,
            timeout: int = SSH_TIMEOUT) -> subprocess.CompletedProcess:
        try:
            return self._run(
                ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes",
                 SSH_TARGET, cmd],
                input=stdin, capture_output=True, text=True,
                check=False, timeout=timeout)
        except subprocess.TimeoutExpired:
            sys.exit(f"error: ssh {SSH_TARGET} timed out after {timeout}s")

    def sudo(self, cmd: str) -> subprocess.CompletedProcess:
        if self._password is None:
            self._password = self._password_fn()
        return self.ssh(f"sudo -S -p '' sh -c {shlex.quote(cmd)}",
                        stdin=self._password + "\n")

    def read_file(self, path: str) -> Optional[str]:
        q = shlex.quote(path)
        r = self.sudo(f"cat {q}")
        if r.returncode != 0:
            return None
        return r.stdout

    def exists(self, path: str) -> bool:
        r = self.sudo(f"test -e {shlex.quote(path)}")
        return r.returncode == 0

    def stage(self, content: str) -> str:
        r = self.ssh(
            "umask 077; t=$(mktemp /tmp/iac-jf-rffmpeg.XXXXXX) && cat > \"$t\" && echo \"$t\"",
            stdin=content)
        tmp = r.stdout.strip()
        if r.returncode != 0 or not tmp.startswith("/tmp/iac-jf-rffmpeg."):
            sys.exit(f"error: staging file failed: {_clean(r.stderr)}")
        return tmp

    def install(self, dest: str, content: str, owner: str, group: str, mode: str) -> None:
        tmp = self.stage(content)
        q_tmp, q_dest = shlex.quote(tmp), shlex.quote(dest)
        r = self.sudo(
            f"install -o {shlex.quote(owner)} -g {shlex.quote(group)} -m {mode} "
            f"{q_tmp} {q_dest}; rc=$?; rm -f {q_tmp}; exit $rc")
        if r.returncode != 0:
            sys.exit(f"error: installing {dest} failed: {_clean(r.stderr)}")

    def replace_in_place(self, dest: str, content: str) -> None:
        """Overwrite an existing root-owned file while keeping its owner and mode."""
        tmp = self.stage(content)
        q_tmp, q_dest = shlex.quote(tmp), shlex.quote(dest)
        r = self.sudo(f"cat {q_tmp} > {q_dest}; rc=$?; rm -f {q_tmp}; exit $rc")
        if r.returncode != 0:
            sys.exit(f"error: replacing {dest} failed: {_clean(r.stderr)}")

    def copy_backup(self, src: str, dest: str) -> None:
        r = self.sudo(f"mkdir -p {shlex.quote(BACKUP_DIR)} && chmod 700 {shlex.quote(BACKUP_DIR)} && "
                      f"cp -p {shlex.quote(src)} {shlex.quote(dest)}")
        if r.returncode != 0:
            sys.exit(f"error: backing up {src} failed: {_clean(r.stderr)}")

    def run_sudo_checked(self, cmd: str, what: str) -> subprocess.CompletedProcess:
        r = self.sudo(cmd)
        if r.returncode != 0:
            sys.exit(f"error: {what} failed (rc={r.returncode}): {_clean(r.stderr)}")
        return r

    def check_venv(self) -> bool:
        q_py = shlex.quote(VENV_PYTHON)
        r = self.sudo(f"test -x {q_py} && {q_py} -c 'import click, yaml' >/dev/null 2>&1")
        return r.returncode == 0

    def check_rffmpeg_db(self) -> bool:
        q_py = shlex.quote(VENV_PYTHON)
        q_bin = shlex.quote(RFFMPEG_BIN)
        r = self.sudo(
            f"test -x {q_bin} && test -f {shlex.quote(STATE_DIR)}/rffmpeg.db && "
            f"sudo -u sc-jellyfin {q_py} {q_bin} status 2>/dev/null | "
            f"grep -Fq {shlex.quote(WORKER_HOST)}")
        return r.returncode == 0

    def synopkg(self, action: str) -> None:
        r = self.sudo(f"{SYNOPKG_BIN} {action} jellyfin")
        if r.returncode != 0:
            sys.exit(f"error: synopkg {action} jellyfin failed: {_clean(r.stderr)}")


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


def compute_plan(remote: Remote) -> tuple[Plan, dict]:
    local_rffmpeg = render_rffmpeg_script(RFFMPEG_SRC.read_text())
    local_config = CONFIG_SRC.read_text()
    tp_threads, tp_priority, timeout_ms = load_trickplay_config(TRICKPLAY_SRC.read_text())
    private_key = get_private_key()

    live_service = remote.read_file(SERVICE_SETUP)
    if live_service is None:
        sys.exit(f"error: cannot read {SERVICE_SETUP}")
    service_desired = render_service_setup(live_service)
    live_encoding = remote.read_file(ENCODING_XML)
    if live_encoding is None:
        sys.exit(f"error: cannot read {ENCODING_XML}")
    encoding_desired = render_encoding_xml(live_encoding)
    live_system = remote.read_file(SYSTEM_XML)
    if live_system is None:
        sys.exit(f"error: cannot read {SYSTEM_XML}")
    system_desired = render_system_xml(live_system, tp_threads, tp_priority, timeout_ms)

    items: List[str] = []
    if not remote.check_venv():
        items.append(f"create Python venv {VENV_DIR} with {' '.join(RFFMPEG_PACKAGES)}")
    if remote.read_file(RFFMPEG_BIN) != local_rffmpeg:
        items.append(f"install {RFFMPEG_BIN} and ffmpeg/ffprobe symlinks")
    if remote.read_file(CONFIG_REMOTE) != local_config:
        items.append(f"install {CONFIG_REMOTE}")
    if remote.read_file(KEY_PATH) != private_key:
        items.append(f"install SSH private key {KEY_PATH}")
    if remote.read_file(SERVICE_SETUP) != service_desired:
        items.append(f"update {SERVICE_SETUP} (TMPDIR, --ffmpeg)")
    if live_encoding != encoding_desired:
        items.append(f"update {ENCODING_XML} (TranscodingTempPath)")
    if live_system != system_desired:
        items.append(
            f"update {SYSTEM_XML} (Trickplay ProcessThreads={tp_threads}, "
            f"ProcessPriority={tp_priority}, ImageExtractionTimeoutMs={timeout_ms})"
        )
    if not remote.check_rffmpeg_db():
        items.append(f"initialize rffmpeg database and add {WORKER_NAME} ({WORKER_HOST})")
        # If the DB check failed only because the binary or venv is new, the
        # apply step re-runs both checks. That is fine.

    state = {
        "rffmpeg": local_rffmpeg,
        "config": local_config,
        "private_key": private_key,
        "service_setup": service_desired,
        "encoding_xml": encoding_desired,
        "system_xml": system_desired,
        "live_service": live_service,
        "live_encoding": live_encoding,
        "live_system": live_system,
    }
    return Plan(items), state


def apply_system_only(remote: Remote, state: dict) -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = f"{BACKUP_DIR}/system.xml.before-{stamp}"
    print("  stop Jellyfin")
    remote.synopkg("stop")
    safe_to_start = True
    try:
        if remote.read_file(SYSTEM_XML) != state["live_system"]:
            sys.exit("error: system.xml changed after the plan; retry after checking the new plan")
        print(f"  backup {SYSTEM_XML} -> {backup}")
        remote.copy_backup(SYSTEM_XML, backup)
        try:
            remote.replace_in_place(SYSTEM_XML, state["system_xml"])
            if remote.read_file(SYSTEM_XML) != state["system_xml"]:
                sys.exit("error: system.xml differs after the write")
        except SystemExit:
            safe_to_start = False
            remote.run_sudo_checked(
                f"cp -p {shlex.quote(backup)} {shlex.quote(SYSTEM_XML)}", "restoring system.xml"
            )
            safe_to_start = remote.read_file(SYSTEM_XML) == state["live_system"]
            if not safe_to_start:
                sys.exit("error: rollback verification failed; Jellyfin remains stopped")
            raise
    finally:
        if safe_to_start:
            print("  start Jellyfin")
            remote.synopkg("start")
    print("Applied and verified system.xml only.")
    return 0


def apply_plan(remote: Remote, plan: Plan, state: dict) -> int:
    if not plan.items:
        print("NAS Jellyfin rffmpeg configuration is up to date.")
        return 0

    for item in plan.items:
        print(f"  PLAN {item}")

    if plan.changes == 1 and state["live_system"] != state["system_xml"]:
        return apply_system_only(remote, state)

    # Directories and ownership first.
    print("  create directories and permissions")
    remote.run_sudo_checked(
        f"set -e; "
        f"install -d -o sc-jellyfin -g synocommunity -m 0755 {shlex.quote(BIN_DIR)}; "
        f"install -d -o sc-jellyfin -g synocommunity -m 0700 {shlex.quote(SSH_DIR)}; "
        f"install -d -o sc-jellyfin -g synocommunity -m 0770 {shlex.quote(STATE_DIR)}; "
        f"install -d -o sc-jellyfin -g synocommunity -m 0775 {shlex.quote(SHARED_ROOT)}; "
        f"install -d -o sc-jellyfin -g synocommunity -m 0775 {shlex.quote(TMP_DIR)}; "
        f"install -d -o sc-jellyfin -g synocommunity -m 0775 {shlex.quote(TRANSCODE_DIR)}; "
        f"install -d -o root -g root -m 0755 /etc/rffmpeg",
        "creating directories")

    if not remote.check_venv():
        print(f"  build Python venv {VENV_DIR}")
        packages = " ".join(shlex.quote(p) for p in RFFMPEG_PACKAGES)
        remote.run_sudo_checked(
            f"python3 -m venv {shlex.quote(VENV_DIR)} && "
            f"{shlex.quote(VENV_DIR)}/bin/pip install --no-cache-dir {packages} && "
            f"chown -R sc-jellyfin:synocommunity {shlex.quote(VENV_DIR)}",
            "building Python venv",)

    # Install wrapper, config, key.
    remote.install(RFFMPEG_BIN, state["rffmpeg"], "sc-jellyfin", "synocommunity", "0755")
    remote.run_sudo_checked(
        f"ln -sfn rffmpeg {shlex.quote(FFMPEG_LINK)} && ln -sfn rffmpeg {shlex.quote(FFPROBE_LINK)}",
        "creating ffmpeg/ffprobe symlinks")
    remote.install(CONFIG_REMOTE, state["config"], "root", "root", "0644")
    remote.install(KEY_PATH, state["private_key"], "sc-jellyfin", "synocommunity", "0600")

    # Stop Jellyfin before editing its startup script and XML config.
    print("  stop Jellyfin")
    remote.synopkg("stop")

    try:
        live_service = state["live_service"]
        if MARKER not in live_service:
            print(f"  backup {SERVICE_SETUP} -> {SERVICE_BACKUP}")
            remote.copy_backup(SERVICE_SETUP, SERVICE_BACKUP)
        if TRANSCODE_DIR not in state["live_encoding"]:
            print(f"  backup {ENCODING_XML} -> {ENCODING_BACKUP}")
            remote.copy_backup(ENCODING_XML, ENCODING_BACKUP)
        if state["live_system"] != state["system_xml"] and not remote.exists(SYSTEM_BACKUP):
            print(f"  backup {SYSTEM_XML} -> {SYSTEM_BACKUP}")
            remote.copy_backup(SYSTEM_XML, SYSTEM_BACKUP)

        if live_service != state["service_setup"]:
            remote.replace_in_place(SERVICE_SETUP, state["service_setup"])
        if state["live_encoding"] != state["encoding_xml"]:
            remote.replace_in_place(ENCODING_XML, state["encoding_xml"])
        if state["live_system"] != state["system_xml"]:
            remote.replace_in_place(SYSTEM_XML, state["system_xml"])

        print("  initialize rffmpeg database")
        q_py, q_bin = shlex.quote(VENV_PYTHON), shlex.quote(RFFMPEG_BIN)
        init_db = (
            f"umask 007; {q_py} {q_bin} init --no-root -y >/dev/null && "
            f"{q_py} {q_bin} add --name {shlex.quote(WORKER_NAME)} "
            f"--weight 1 {shlex.quote(WORKER_HOST)} >/dev/null"
        )
        remote.run_sudo_checked(
            f"sudo -u sc-jellyfin sh -c {shlex.quote(init_db)}",
            "initializing rffmpeg database")
    except SystemExit:
        print("  restart Jellyfin after failed apply")
        remote.synopkg("start")
        raise

    print("  start Jellyfin")
    remote.synopkg("start")
    print("  verify local configuration")
    ok = True
    if remote.read_file(RFFMPEG_BIN) != state["rffmpeg"]:
        print("  VERIFY FAIL rffmpeg script differs")
        ok = False
    if remote.read_file(SERVICE_SETUP) != state["service_setup"]:
        print("  VERIFY FAIL service-setup differs")
        ok = False
    if remote.read_file(ENCODING_XML) != state["encoding_xml"]:
        print("  VERIFY FAIL encoding.xml differs")
        ok = False
    if remote.read_file(SYSTEM_XML) != state["system_xml"]:
        print("  VERIFY FAIL system.xml differs")
        ok = False
    if not remote.check_rffmpeg_db():
        print("  VERIFY FAIL rffmpeg status does not list the worker")
        ok = False
    print("Applied and verified." if ok else "Apply verification FAILED.")
    return 0 if ok else 1


def cmd_apply(remote: Remote, system_only: bool = False) -> int:
    plan, state = compute_plan(remote)
    if system_only and plan.items and not (
        plan.changes == 1 and state["live_system"] != state["system_xml"]
    ):
        sys.exit("error: plan includes changes outside system.xml; run the dry run to review")
    return apply_plan(remote, plan, state)


def cmd_check(remote: Remote) -> int:
    plan, _ = compute_plan(remote)
    if not plan.items:
        print("NAS Jellyfin rffmpeg configuration is up to date.")
        return 0
    print("Drift detected:")
    for item in plan.items:
        print(f"  - {item}")
    return 1


def cmd_revert(remote: Remote) -> int:
    print("  stop Jellyfin")
    remote.synopkg("stop")
    try:
        live_service = remote.read_file(SERVICE_SETUP)
        if remote.exists(SERVICE_BACKUP) and live_service and MARKER in live_service:
            print(f"  restore {SERVICE_SETUP} from {SERVICE_BACKUP}")
            remote.run_sudo_checked(
                f"cp -p {shlex.quote(SERVICE_BACKUP)} {shlex.quote(SERVICE_SETUP)}",
                "restoring service-setup")
        else:
            print("  no service-setup backup to restore")
        live_encoding = remote.read_file(ENCODING_XML)
        if remote.exists(ENCODING_BACKUP) and live_encoding and TRANSCODE_DIR in live_encoding:
            print(f"  restore {ENCODING_XML} from {ENCODING_BACKUP}")
            remote.run_sudo_checked(
                f"cp -p {shlex.quote(ENCODING_BACKUP)} {shlex.quote(ENCODING_XML)}",
                "restoring encoding.xml")
        else:
            print("  no encoding.xml backup to restore")
        live_system = remote.read_file(SYSTEM_XML)
        backup_system = remote.read_file(SYSTEM_BACKUP) if remote.exists(SYSTEM_BACKUP) else None
        if live_system and backup_system:
            old_threads, old_priority = extract_trickplay_values(backup_system)
            if old_threads is not None and old_priority:
                restored_system = render_system_xml(live_system, old_threads, old_priority)
                if restored_system != live_system:
                    print(f"  restore trickplay settings in {SYSTEM_XML} from {SYSTEM_BACKUP}")
                    remote.replace_in_place(SYSTEM_XML, restored_system)
                else:
                    print("  trickplay settings already match backup")
            else:
                print("  system.xml backup has no trickplay values")
        else:
            print("  no system.xml backup to restore")
    finally:
        print("  start Jellyfin")
        remote.synopkg("start")
    print("Reverted.")
    return 0


def main(argv: Optional[List[str]] = None, remote: Optional[Remote] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="install files, update Jellyfin, restart")
    mode.add_argument("--apply-system-only", action="store_true", help="apply only if system.xml is the sole change, then restart")
    mode.add_argument("--check", action="store_true", help="dry run; exit 1 if anything would change")
    mode.add_argument("--revert", action="store_true", help="restore Jellyfin backups and restart")
    parser.add_argument("--dry-run", action="store_true", help="show planned changes without writing")
    args = parser.parse_args(argv)

    if args.dry_run and (args.apply or args.apply_system_only or args.check or args.revert):
        parser.error("--dry-run cannot be combined with another mode")

    remote = remote or Remote()
    if args.revert:
        return cmd_revert(remote)
    if args.check:
        return cmd_check(remote)
    if args.apply or args.apply_system_only:
        return cmd_apply(remote, system_only=args.apply_system_only)

    plan, _ = compute_plan(remote)
    if not plan.items:
        print("NAS Jellyfin rffmpeg configuration is up to date.")
        return 0
    print("Planned changes (dry run; pass --apply to make them):")
    for item in plan.items:
        print(f"  - {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
