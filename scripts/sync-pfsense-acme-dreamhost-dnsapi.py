#!/usr/bin/env python3
"""
Install the DreamHost API v1 DNS hook into the pfSense ACME package.

Source: pfsense/acme/dnsapi/dns_dreamhost.sh (upstream acme.sh 3.1.8)
Target: /usr/local/pkg/acme/dnsapi/dns_dreamhost.sh on pfSense

pfSense-pkg-acme 1.3.2 ships acme.sh 3.1.5, whose DreamHost hook uses the retired
legacy DreamHost API. This override installs the upstream 3.1.8 hook.

A package update overwrites the target file. Re-run --apply (or --check) after
any pfSense-pkg-acme update. First --apply keeps the original as
`dns_dreamhost.sh.pfsense-pkg-orig`; --rollback restores it.

Usage:
    scripts/sync-pfsense-acme-dreamhost-dnsapi.py            # dry run
    scripts/sync-pfsense-acme-dreamhost-dnsapi.py --check    # exit 1 on drift
    scripts/sync-pfsense-acme-dreamhost-dnsapi.py --apply
    scripts/sync-pfsense-acme-dreamhost-dnsapi.py --rollback
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE = REPO_ROOT / "pfsense" / "acme" / "dnsapi" / "dns_dreamhost.sh"

SSH = ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", "pfsense"]
TARGET = "/usr/local/pkg/acme/dnsapi/dns_dreamhost.sh"
BACKUP = TARGET + ".pfsense-pkg-orig"
TMP = TARGET + ".new"


def ssh(cmd: str, data: bytes | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
    r = subprocess.run(SSH + [cmd], input=data, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).decode(errors="replace").strip()
        raise SystemExit(f"error: ssh '{cmd}' failed (rc={r.returncode}): {err[:300]}")
    return r


def remote_sha(path: str) -> str | None:
    r = subprocess.run(SSH + [f"sha256 -q {path} 2>/dev/null || true"], capture_output=True, timeout=30)
    value = r.stdout.decode(errors="replace").strip()
    return value if len(value) == 64 else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="install the hook and verify its hash")
    ap.add_argument("--rollback", action="store_true", help="restore the package original backup")
    ap.add_argument("--check", action="store_true", help="dry run; exit 1 if the target differs")
    args = ap.parse_args()

    if sum([args.apply, args.rollback, args.check]) > 1:
        ap.error("--apply, --rollback and --check are mutually exclusive")

    if not SOURCE.is_file():
        print(f"error: {SOURCE} not found", file=sys.stderr)
        return 2
    wanted = SOURCE.read_bytes()
    wanted_sha = hashlib.sha256(wanted).hexdigest()
    current_sha = remote_sha(TARGET)

    if args.rollback:
        backup_sha = remote_sha(BACKUP)
        if backup_sha is None:
            print(f"error: no backup at {BACKUP}", file=sys.stderr)
            return 2
        ssh(f"cp -p {BACKUP} {TARGET}")
        got = remote_sha(TARGET)
        if got != backup_sha:
            print(f"error: rollback hash mismatch (got {got}, backup {backup_sha})", file=sys.stderr)
            return 1
        print(f"restored {TARGET} from {BACKUP} (sha256 {got})")
        return 0

    if current_sha == wanted_sha:
        print(f"in sync: {TARGET} sha256 {wanted_sha}")
        return 0

    print(f"UPDATE {TARGET}")
    print(f"  sha256 current={current_sha or 'missing'} -> desired={wanted_sha}")
    if not args.apply:
        print("drift found. Re-run with --apply." if args.check else "dry run, nothing written.")
        return 1 if args.check else 0

    backup_sha = remote_sha(BACKUP)
    if backup_sha is None:
        print(f"  backing up package original to {BACKUP}")
        ssh(f"cp -p {TARGET} {BACKUP}")
    ssh(f"cat > {TMP}", data=wanted, timeout=30)
    ssh(f"chmod 555 {TMP} && mv {TMP} {TARGET}")
    got = remote_sha(TARGET)
    if got != wanted_sha:
        print(f"error: installed hash mismatch (got {got}, want {wanted_sha})", file=sys.stderr)
        return 1
    print(f"  installed and verified: {TARGET} sha256 {got}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
