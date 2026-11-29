#!/usr/bin/env python3
"""
Sync MinIO root-owned service accounts to every MinIO site.

Source of truth: minio/service-accounts.json  (+ minio/policies/*.json)
Keys:            Vault. The access key and secret key of each account are read from the
                 Vault path named in the source file. They never appear in the repo or in output.

Why this exists: MinIO site replication copies users and policies, but it does NOT copy
root-owned service accounts. Each site needs its own copy of the account, created with the
SAME access key and secret key, so one set of Vault credentials works on both sites.
minio-2 was rebuilt from an empty data directory on 2026-11-05 without them. Prometheus then got
403 from minio-2, and Thanos requests that the s3.d proxy sent to minio-2 failed with
"The Access Key Id you provided does not exist in our records".

Modes:

    scripts/sync-minio-service-accounts.py                 # dry run, all sites. Read-only.
    scripts/sync-minio-service-accounts.py --check         # same, exit 1 if any site differs or fails the login test
    scripts/sync-minio-service-accounts.py --site m2 --apply

Each account is compared on: it exists, name, description, status on, no expiry, policy document.
It is also tested for real: the thanos account gets HTTP 200 from a signed HEAD on the `thanos` bucket, and the metrics account
must get HTTP 200 from the Prometheus endpoint with the JWT stored in Vault. The secret key is
not readable from MinIO, so the login test is the only proof that the keys match.

--apply (needs --site, one site at a time):
    1. read the live state first
    2. create a missing account (`mc admin user svcacct add`) or fix a different one (`edit`)
    3. read it back and run the login test. Exit non-zero if either fails.
    A timeout on a write is never retried. The script reads the live state again and decides
    from that (operating rule 9: a timeout does not prove the write failed).

Secrets: the parent (root) login goes to `mc` through an environment variable. The secret key of a
NEW account must go on the `mc` command line (`--secret-key`), so it is visible in `ps` on this
Mac for the short time that call runs. All output is scrubbed of both keys.

Vault: VAULT_ADDR defaults to the direct address (the vhost flaps). The token comes from
VAULT_TOKEN or the macOS Keychain item `vault-root-token`.
"""

from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE = REPO_ROOT / "minio" / "service-accounts.json"
VAULT_ADDR_DEFAULT = "http://192.168.59.25:8200"
KEYCHAIN_VAULT_TOKEN_SERVICE = "vault-root-token"
MC_TIMEOUT_S = 180
HTTP_TIMEOUT_S = 30


class Fail(Exception):
    pass


# ---------------------------------------------------------------------------- vault


def vault_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("VAULT_ADDR", VAULT_ADDR_DEFAULT)
    if not env.get("VAULT_TOKEN"):
        who = subprocess.check_output(["whoami"], text=True).strip()
        r = subprocess.run(
            ["security", "find-generic-password", "-w", "-s", KEYCHAIN_VAULT_TOKEN_SERVICE, "-a", who],
            capture_output=True, text=True, check=False,
        )
        if r.returncode != 0:
            raise Fail("no VAULT_TOKEN and the Keychain item `vault-root-token` is not readable")
        env["VAULT_TOKEN"] = r.stdout.strip()
    return env


def vault_get(path: str, env: dict[str, str]) -> dict[str, str]:
    r = subprocess.run(["vault", "kv", "get", "-format=json", path], capture_output=True, text=True, env=env, check=False)
    if r.returncode != 0:
        raise Fail(f"vault read of {path} failed: {r.stderr.strip()[:200]}")
    return json.loads(r.stdout)["data"]["data"]


# ------------------------------------------------------------------------------- mc


def find_mc() -> str:
    cands = [os.environ.get("MC", ""), shutil.which("mc") or ""]
    cands += sorted(glob.glob(os.path.expanduser("~/.local/share/mise/installs/mc/*/mc")), reverse=True)
    for c in cands:
        if c and os.access(c, os.X_OK):
            r = subprocess.run([c, "--version"], capture_output=True, text=True, check=False)
            if r.returncode == 0 and "mc version" in r.stdout:
                return c
    raise Fail("no working `mc` found. Set MC=/path/to/mc, or install it with mise")


@dataclass
class Account:
    name: str
    description: str
    access_key: str
    secret_key: str
    policy_path: Path
    policy: dict
    check: dict


class Ctx:
    def __init__(self, spec: dict, mc: str, vault: dict[str, str]):
        self.spec = spec
        self.mc = mc
        self.vault = vault
        self.cfg = tempfile.mkdtemp(prefix="mc-svc-")
        root = vault_get(spec["parent_user"]["vault_path"], vault)
        self.root_user = root[spec["parent_user"]["user_field"]]
        self.root_pass = root[spec["parent_user"]["password_field"]]
        self.secrets: list[str] = [self.root_pass]
        self.accounts: list[Account] = []
        for a in spec["accounts"]:
            kv = vault_get(a["vault_path"], vault)
            ak, sk = kv[a["access_key_field"]], kv[a["secret_key_field"]]
            self.secrets += [ak, sk]
            ppath = REPO_ROOT / a["policy"]
            self.accounts.append(Account(a["name"], a["description"], ak, sk, ppath, json.loads(ppath.read_text()), a["check"]))

    def close(self) -> None:
        shutil.rmtree(self.cfg, ignore_errors=True)

    def scrub(self, text: str) -> str:
        for s in self.secrets:
            if s:
                text = text.replace(s, "<redacted>")
        return text

    def mc_run(self, site: str, args: list[str], timeout: int = MC_TIMEOUT_S) -> subprocess.CompletedProcess:
        ep = self.spec["sites"][site]["endpoint"]
        scheme, rest = ep.split("://", 1)
        env = dict(os.environ)
        env["MC_CONFIG_DIR"] = self.cfg
        # mc does NOT percent-decode MC_HOST_* values, so the login goes in raw. That works for
        # every character except these, which would break the URL. Fail clearly instead of guessing.
        if re.search(r"[/@:?#%\s]", self.root_user + self.root_pass):
            raise Fail("the root login has a character that cannot go in an MC_HOST URL (one of / @ : ? # % or a space)")
        env[f"MC_HOST_{site}"] = f"{scheme}://{self.root_user}:{self.root_pass}@{rest}"
        return subprocess.run([self.mc, *args], capture_output=True, text=True, env=env, check=False, timeout=timeout)


# ------------------------------------------------------------------------ live state


def _canon(node):
    """Sort every list. MinIO returns the actions and resources of a policy in a random order on each
    read, because it keeps them as a set. In an IAM policy the order of such lists has no meaning."""
    if isinstance(node, dict):
        return {k: _canon(v) for k, v in node.items()}
    if isinstance(node, list):
        items = [_canon(v) for v in node]
        return sorted(items, key=lambda v: json.dumps(v, sort_keys=True))
    return node


def normalize(doc: dict) -> str:
    return json.dumps(_canon(doc), indent=2, sort_keys=True)


def parse_info(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


MISSING_MARKERS = ("not found", "does not exist", "no such", "specified service account")
TRANSIENT_MARKERS = ("not initialized", "try again", "timed out", "timeout", "temporarily", "connection reset", "reset by peer", "deadline")
READ_TRIES = 4


def mc_read(ctx: Ctx, site: str, args: list[str]) -> subprocess.CompletedProcess:
    """A read-only mc call. Retry while MinIO answers with a transient error (its drive can drop for a moment)."""
    r = None
    for i in range(READ_TRIES):
        try:
            r = ctx.mc_run(site, args)
        except subprocess.TimeoutExpired:
            r = subprocess.CompletedProcess(args, 124, "", "timed out")
        if r.returncode == 0:
            return r
        msg = (r.stderr + r.stdout).lower()
        if any(m in msg for m in MISSING_MARKERS):
            return r
        if not any(m in msg for m in TRANSIENT_MARKERS) or i == READ_TRIES - 1:
            return r
        time.sleep(3 * (i + 1))
    return r  # pragma: no cover


def read_account(ctx: Ctx, site: str, acct: Account) -> dict | None:
    """Return the live state, or None when the account is absent. Raise on any other error."""
    r = mc_read(ctx, site, ["admin", "user", "svcacct", "info", site, acct.access_key])
    if r.returncode != 0:
        msg = (r.stderr + r.stdout).lower()
        if any(m in msg for m in MISSING_MARKERS):
            return None
        raise Fail(f"{site}/{acct.name}: reading the account failed: {ctx.scrub((r.stderr or r.stdout).strip())[:200]}")
    info = parse_info(r.stdout)
    pr = mc_read(ctx, site, ["admin", "user", "svcacct", "info", site, acct.access_key, "--policy"])
    if pr.returncode != 0:
        raise Fail(f"{site}/{acct.name}: reading the policy failed: {ctx.scrub((pr.stderr or pr.stdout).strip())[:200]}")
    i = pr.stdout.find("{")
    if i < 0:
        raise Fail(f"{site}/{acct.name}: the policy read returned no JSON")
    try:
        policy = json.loads(pr.stdout[i:])
    except json.JSONDecodeError as e:
        raise Fail(f"{site}/{acct.name}: the policy read returned bad JSON: {e}") from e
    return {"info": info, "policy": policy}


def diffs(acct: Account, live: dict) -> list[str]:
    out: list[str] = []
    info = live["info"]
    if info.get("Name") != acct.name:
        out.append(f"name is {info.get('Name')!r}, want {acct.name!r}")
    if info.get("Description") != acct.description:
        out.append("description differs")
    if info.get("Status", "").lower() != "on":
        out.append(f"status is {info.get('Status')!r}, want 'on'")
    if info.get("Expiration", "no-expiry") != "no-expiry":
        out.append(f"expiration is {info.get('Expiration')!r}, want no-expiry")
    if normalize(live["policy"]) != normalize(acct.policy):
        out.append("policy differs from " + str(acct.policy_path.relative_to(REPO_ROOT)))
    return out


# --------------------------------------------------------------------- login tests


def sigv4_head_bucket(endpoint: str, access_key: str, secret_key: str, bucket: str, region: str = "us-east-1") -> tuple[bool, str]:
    """Signed HEAD /<bucket>. Return (ok, reason). MinIO answers 200 only when the key is valid and may list the bucket."""
    host = urllib.parse.urlparse(endpoint).netloc
    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date, date = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(b"").hexdigest()
    query = ""
    signed = "host;x-amz-content-sha256;x-amz-date"
    canonical = "\n".join([
        "HEAD", f"/{bucket}", query,
        f"host:{host}", f"x-amz-content-sha256:{payload_hash}", f"x-amz-date:{amz_date}", "", signed, payload_hash,
    ])
    scope = f"{date}/{region}/s3/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])

    def _h(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()

    k = _h(_h(_h(_h(("AWS4" + secret_key).encode(), date), region), "s3"), "aws4_request")
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        f"{endpoint}/{bucket}",
        method="HEAD",
        headers={
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={sig}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
            return resp.status == 200, f"HEAD bucket {bucket} (HTTP {resp.status})"
    except urllib.error.HTTPError as e:
        reason = {403: "key rejected or not allowed", 404: "bucket not found", 503: "IAM not ready"}.get(e.code, "")
        return False, f"HTTP {e.code} {reason}".strip()
    except Exception as e:  # noqa: BLE001 - report any network failure as a failed test
        return False, f"{type(e).__name__}: {str(e)[:100]}"


def login_test(ctx: Ctx, site: str, acct: Account) -> tuple[bool, str]:
    ep = ctx.spec["sites"][site]["endpoint"]
    chk = acct.check
    if chk["type"] == "s3-list":
        # A signed HEAD on the bucket. It needs a valid key and the list permission. It does not scan the
        # bucket, which holds hundreds of thousands of entries and takes minutes on a slow drive.
        return sigv4_head_bucket(ep, acct.access_key, acct.secret_key, chk["bucket"])
    if chk["type"] == "prometheus-jwt":
        jwt = vault_get(chk["jwt_vault_path"], ctx.vault)[chk["jwt_field"]]
        ctx.secrets.append(jwt)
        req = urllib.request.Request(ep + chk["path"], headers={"Authorization": f"Bearer {jwt}"})
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
                return resp.status == 200, f"HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            return False, f"HTTP {e.code}"
        except Exception as e:  # noqa: BLE001 - report any network failure as a failed test
            return False, ctx.scrub(f"{type(e).__name__}: {e}")[:140]
    raise Fail(f"unknown check type {chk['type']!r}")


# ----------------------------------------------------------------------- operations


WRITE_TRIES = 4


def create_account(ctx: Ctx, site: str, acct: Account) -> None:
    args = [
        "admin", "user", "svcacct", "add", site, ctx.root_user,
        "--access-key", acct.access_key, "--secret-key", acct.secret_key,
        "--policy", str(acct.policy_path), "--name", acct.name, "--description", acct.description,
    ]
    for attempt in range(1, WRITE_TRIES + 1):
        try:
            r = ctx.mc_run(site, args)
        except subprocess.TimeoutExpired:
            # A timeout does not prove the write failed (rule 9). Read the live state. Never resend.
            print(f"  {site}/{acct.name}: create timed out. Reading the live state, not retrying.")
            if read_account(ctx, site, acct) is None:
                raise Fail(f"{site}/{acct.name}: create timed out and the account is still absent. Check {site}, then run again.") from None
            return
        if r.returncode == 0:
            return
        msg = ctx.scrub((r.stderr or r.stdout).strip())
        low = msg.lower()
        if "already exist" in low:
            print(f"  {site}/{acct.name}: the account already exists")
            return
        # An explicit error answer proves the write did not happen, so a retry is safe.
        if any(m in low for m in TRANSIENT_MARKERS) and attempt < WRITE_TRIES:
            print(f"  {site}/{acct.name}: create answered '{msg[:90]}'. Retry {attempt}/{WRITE_TRIES - 1} in {5 * attempt}s")
            time.sleep(5 * attempt)
            continue
        raise Fail(f"{site}/{acct.name}: create failed: {msg[:300]}")


def edit_account(ctx: Ctx, site: str, acct: Account) -> None:
    args = [
        "admin", "user", "svcacct", "edit", site, acct.access_key,
        "--policy", str(acct.policy_path), "--name", acct.name, "--description", acct.description,
    ]
    try:
        r = ctx.mc_run(site, args)
    except subprocess.TimeoutExpired:
        print(f"  {site}/{acct.name}: edit timed out. Reading the live state, not retrying.")
        return
    if r.returncode != 0:
        raise Fail(f"{site}/{acct.name}: edit failed: {ctx.scrub((r.stderr or r.stdout).strip())[:300]}")


def report(ctx: Ctx, site: str) -> int:
    """Print the state of every account on one site. Return the number of problems."""
    problems = 0
    for acct in ctx.accounts:
        live = read_account(ctx, site, acct)
        ok, why = login_test(ctx, site, acct)
        if live is None:
            state = "MISSING"
        else:
            d = diffs(acct, live)
            state = "ok" if not d else "DIFFERS: " + "; ".join(d)
        login = "login ok" if ok else f"LOGIN FAILS ({why})"
        print(f"  {site:3} {acct.name:8} {state:12} | {login}")
        if state != "ok" or not ok:
            problems += 1
    return problems


def apply_site(ctx: Ctx, site: str) -> int:
    for acct in ctx.accounts:
        live = read_account(ctx, site, acct)
        if live is None:
            print(f"  {site}/{acct.name}: missing, creating")
            create_account(ctx, site, acct)
        else:
            d = diffs(acct, live)
            if d:
                print(f"  {site}/{acct.name}: differs ({'; '.join(d)}), editing")
                edit_account(ctx, site, acct)
            else:
                print(f"  {site}/{acct.name}: already matches the source")
    print("after:")
    return report(ctx, site)


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync MinIO service accounts", formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", choices=["m1", "m2"], help="one site (required with --apply)")
    ap.add_argument("--apply", action="store_true", help="create or fix accounts on --site")
    ap.add_argument("--check", action="store_true", help="exit 1 if any site differs or fails the login test")
    args = ap.parse_args()
    if args.apply and not args.site:
        ap.error("--apply needs --site (one site at a time)")

    ctx = None
    try:
        spec = json.loads(SOURCE.read_text())
        ctx = Ctx(spec, find_mc(), vault_env())
        sites = [args.site] if args.site else list(spec["sites"])
        problems = 0
        for site in sites:
            print(f"{site} ({spec['sites'][site]['endpoint']}):")
            problems += apply_site(ctx, site) if args.apply else report(ctx, site)
        if args.apply:
            return 0 if problems == 0 else 2
        if problems:
            print(f"{problems} problem(s). Run with --site <site> --apply to fix.")
        return 1 if (args.check and problems) else 0
    except Fail as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    finally:
        if ctx:
            ctx.close()


if __name__ == "__main__":
    sys.exit(main())
