# ⛔ Operating non-negotiables — homelab inventory

Read this before ANY infrastructure change. It overrides speed/convenience.
Auto-loaded at session start. The IaC-guard `PreToolUse` hook that re-surfaced these on risky Bash
commands was **removed 2026-08-18**, so there is no tool-time gate any more — these rules are
self-enforced, which matters most in long sessions where context decays.
This file is the single source of truth — CLAUDE.md and AGENTS.md point here.
**Applies to every AI agent and every session** (Claude Code, pi, Codex, Devin, sub-agents, …),
including sessions already running when this rule was adopted (2026-11-08).

## 0. GOLDEN RULE: no billable or new cloud resources without explicit acceptance

User requirement, recorded 2026-11-28. It applies to every agent, every session, every project and
the user scope. It ranks above every other rule in this file. Break-glass does not cover it.

- **Never add anything that can create a bill.** This includes a billing account link, a paid plan,
  a trial, a marketplace item, a VM, a bucket, a database, a managed service, a paid API or a domain.
- **Any new cloud-type resource needs acceptance, even when it is free.** Examples: a cloud project,
  an enabled API, an OAuth client, a service account, an Apps Script project, a tunnel, a bucket,
  a SaaS account or an API key.
- **Acceptance must be unambiguous and unmistakable.** Before you act, state the resource, the provider,
  the account, the cost (free or billable, and why) and how to delete it. The user must name that
  resource and say yes in the current session. "Go ahead", "do it all", silence, or approval of a
  wider task do not count.
- **Save evidence before you create it.** Write
  `docs/operations/evidence/<date>-cloud-resource-<name>.md` with the request, the user's exact words
  of acceptance, the time, the billing status check and the delete steps. Add it to the PR.
- **If the resource can be billable, stop.** Do not create it. Ask for a separate acceptance of the cost.
- **If you find a resource that was created without acceptance,** stop, report it with evidence,
  and ask whether to keep it or delete it. Do not delete it without approval either.

## 1. RULE #1 — PR → merge → apply from `main`. No exceptions without explicit approval.
Every change to this repo **and** every change to live infrastructure follows this order.
No step may be skipped or reordered.

1. **Branch.** Create a worktree and branch from an up-to-date `origin/main`
   (`git fetch && git worktree add -b <type>/<topic> .worktrees/<topic> origin/main`).
   Never base work on another unmerged branch.
2. **Change + check locally.** Edit the declarative source. Run pre-commit,
   `terraform fmt`/`validate`, and a **plan or dry run** of the apply tool. Commit.
3. **PR.** Push, then `gh pr create --base main`. The PR body lists the apply targets, the
   expected diff, and the rollback.
4. **Merge.** Wait until **all required CI checks pass**, then squash-merge
   (`gh pr merge --squash --admin`; the admin flag only bypasses the solo-maintainer review
   requirement, **never failing checks**).
5. **Apply from merged `main` only.** Use a clean, detached checkout of the merge commit
   (`git fetch && git worktree add --detach .worktrees/apply-main origin/main`, or
   `git -C .worktrees/apply-main checkout --detach origin/main`). Never apply from a
   feature branch, an unmerged worktree, or a dirty tree.
   - Plan first. Apply **only the diff this PR introduced**. If the plan shows any other
     change (drift from unmerged or hand-made live changes), do **not** apply it: use
     `-target` for this PR's resources and report the drift to the user.
   - Portainer Terraform state is local: pass
     `-state=<main worktree>/terraform/portainer/terraform.tfstate` and back it up first.
   - Run `terraform init` in the apply checkout so it uses the **committed**
     `.terraform.lock.hcl`. Never symlink or borrow another checkout's `.terraform`, which
     may hold different provider versions than the ones that wrote the shared state.
6. **Verify + record.** Check the live result. Commit the evidence to your local branch.
   Post a short summary as a comment on the PR, for example a plan with "No changes" or
   health checks.

**Prohibited:** applying anything (`terraform apply`, `scripts/sync-*.py --apply`,
`scripts/portainer-redeploy.py`, API or SSH changes) before its PR is merged. Also
prohibited: leaving applied changes unmerged, and merging with red checks.
"Apply" covers every tool in the table in section 2, not only Terraform.

### When to open a PR

The local clone is the repo. A commit on a local branch (in a worktree) saves work and
evidence. That commit is enough for the evidence rule. It needs no PR.

A PR is only the way to change `main`. Open one when one of these is true:

- The change will be applied to live infrastructure with any tool from section 2.
- The change edits a declarative source, a script, a rule, or a doc that must be on `main`.

Do not open a PR that holds only evidence or notes. Commit them on your local branch.
Then add them to the next PR for the same work, or to one docs PR when the work item ends.
Never push to `main` directly. Keep the local branches (section 10 and the branch rules).

Docs-only and rule-only changes that go to `main` follow steps 1–4 (no apply step).

**Emergency exception (break-glass):** only when the user explicitly approves *that specific*
out-of-order action in the current session (e.g. an outage fix). Afterwards, open the PR in
the same session, label it `post-hoc` in the title/body, merge it, and confirm that a plan
from `main` shows no changes.

## 2. IaC only — never touch a host/router config directly
Every change goes through a declarative source in the repo, then a tool applies it.
**IaC is NOT only Terraform.** Map of surface → source → apply:

| Surface | Declarative source | Apply with |
|---|---|---|
| Portainer stacks, Cloudflare, Vault config | `terraform/<domain>/` | `terraform apply` |
| pfSense (cron, scripts, ACME, host-overrides) | `pfsense/*.yml`, `pfsense/scripts/` | `scripts/sync-pfsense-*.py`, `scripts/sync-host-*.py` |
| pfSense ACME certificate definitions | `pfsense/acme-certificates.yml` | `scripts/sync-pfsense-acme-certificates.py` (`--apply`, then `--issue`) |
| Rundeck jobs | `rundeck/jobs/*.yaml` | API import (see `rundeck/README.md`) |
| DNS zones | pihole `dnsmasq.d/*.conf` via Compose `configs:` | `terraform/portainer` |
| Grafana dashboards | `terraform/portainer/stacks/grafana-dashboards/*.json` | terraform + `scripts/portainer-redeploy.py` |
| NAS kernel tuning (sysctl) | `nas/tuning/sysctl.yml` | `scripts/sync-nas-tuning.py` |
| Docker daemon config | `hosts/<host>/etc/docker/daemon.json` | `scripts/sync-docker-daemon.py` |
| pfSense NordVPN client (WireGuard, NAS policy route, kill switch) | `pfsense/nordvpn.yml` | `scripts/sync-pfsense-nordvpn.py` |
| pfSense firewall limits, system tunables, PHP memory | `pfsense/firewall-limits.yml`, `pfsense/system-tunables.yml` | `scripts/sync-pfsense-firewall-limits.py`, `scripts/sync-pfsense-system-tunables.py` |
| pfSense REST API package (after every upgrade) | `pfsense/restapi.yml` | `scripts/sync-pfsense-restapi.py` |
| pfSense DHCP reservations | `pfsense/dhcp-static-mappings.yml` | `scripts/sync-pfsense-dhcp-static-mappings.py` (PHP writer; see rule 9) |
| pfSense printer internet block | `pfsense/printers.yml` | `scripts/sync-pfsense-printers.py` |
| VM guest network (netplan) | `hosts/<vm>/etc/netplan/*.yaml` | `scripts/sync-guest-netplan.py --guest <vm> --apply` |
| MinIO service accounts (per site) | `minio/service-accounts.json`, `minio/policies/*.json` | `scripts/sync-minio-service-accounts.py --site <m1\|m2> --apply` |
| Docker host NFS mounts | `hosts/<host>/etc/nfs-mounts.fstab` | `scripts/sync-nfs-mounts.py --host <dm\|ds-1\|ds-2> --apply` |
| Proxmox NFS mounts | `hosts/proxmox-nfs-storage.json` | `scripts/sync-proxmox-nfs-storage.py --apply` |

**Never** SSH in and edit `config.xml`, run `write_config` by hand (the repo's DHCP writer in rule 9 is the one
exception), hand-place a cron/script,
or scp config to a host. If a surface has no IaC path yet, **add one** (declarative
source + sync) — do not make the change manually.

## 3. Destructive / host / network changes need approval FIRST
Link bounces (`ifconfig down/up`), `pfctl -F/-d`, `docker rm -f`, VM/LXC stop, reboots,
disk ops: present options + rollback, get explicit user approval **before** acting.

## 4. Before any mutating action, state five things
which merged PR (rule #1) · which IaC mechanism · is it destructive/host-level? · rollback · approved?

## 5. Re-ground when context gets polluted
When scope grows past the original ask, or several changes pile up, **STOP and re-read
this file** before continuing. Long sessions dilute these rules — re-anchor deliberately.

## 6. Secrets: Vault only
`vault.d.lcamaral.com` round-robins across rproxy IPs and flaps if one is dead — use the
direct address `http://192.168.59.25:8200` when it times out. Never hardcode secrets.
If Vault is unreachable because of a network outage, use the Keychain **backup** items for
the Omada controller and switch24a. They are listed in `CLAUDE.md` and
`docs/network/keychain-credential-backup.md`. Vault stays the source of truth.

## 7. NFS is the storage architecture — never propose moving off it
NFS (`/nfs/dockermaster` → Synology NAS) is the deliberate, fixed storage backend for this
homelab. Do **not** suggest, offer, or recommend moving any service's data off NFS (to local
disk or anywhere else) unless the user explicitly instructs it. When something is I/O-slow,
treat NFS latency/saturation as a given and solve *within* that constraint — concurrency,
batching, indexing, or scheduling — never by relocating storage.

**NAS address.** Mount the NAS only through `192.168.1.50` (`bond0.10`). Never use `192.168.2.50`
(`eth4.10`): it loses 26 to 36 percent of full-size frames behind switch port Te1/0/25. The source is
`hosts/<host>/etc/nfs-mounts.fstab`. Apply it with `scripts/sync-nfs-mounts.py`. Read
`docs/operations/nfs-mounts.md` first. A Linux NFS 4.1 client merges mounts of one NAS into one session,
so a probe that mounts the new address while old mounts exist tests the old address.

## 8. Deliver the whole request. Do not wait for a side effect.
Finish every deliverable the user named, in the order they gave. If they asked for a
setting to be applied, apply it through the IaC path and verify it. Do not leave it to
a passive mechanism, such as a DHCP renewal, a timer, or the next reboot.
If something blocks a step, say so and ask. Do not stop at a partial result and report
that the rest "will happen later".

Example, 2026-11-16: the user asked for two steps. First, reserve `192.168.32.40` for the
Omada VM in pfSense DHCP. Second, set the VM's own configuration to the static address through
IaC. The agent did step one and then waited for the VM's lease to renew. The user had to
correct this. The second step needed its own IaC path (`hosts/<vm>/etc/netplan` and
`scripts/sync-guest-netplan.py`).

## 9. Lessons from the 2026-11-16 network outage
- **Never resend a write after a timeout.** A timeout does not prove the write failed.
  Read the live state first. The old DHCP sync resent a POST three times.
- **pfSense REST `static_mapping` is too slow here.** A write ran 180 s and a read ran 56 s,
  because the API loads all 258 HOME reservations. HAProxy also cuts requests at 30 s. Use
  `scripts/sync-pfsense-dhcp-static-mappings.py`. It runs PHP on pfSense with the same calls
  as the GUI (`config_set_path`, `write_config`). It validates first, writes once, and reads
  the result back. `--activate` reloads only dhcpd. Re-run the dry run after a pfSense upgrade.
  REST is still fine for small models, such as host overrides.
- **Use the ADMIN path for pfSense during network work.** `192.168.32.33` (igc3) stays up when the
  `ix0` trunk is down. The stored host key is under `[192.168.4.1]:3220`, so pass
  `-o HostName=192.168.32.33 -o HostKeyAlias='[192.168.4.1]:3220'`.
- **Vault sits behind `ix0`.** If the trunk is down, Vault is unreachable. Use the Keychain
  backup items in `docs/network/keychain-credential-backup.md`.
- **Do not trust a success line from your own probe.** A pfSense rule redirects HOME traffic
  for public DNS servers, such as `1.1.1.1`, to its own HAProxy. HTTP 503 from `1.1.1.1` is not
  internet access. Test with a real site.
- **Say who changed what.** Check `/cf/conf/config.xml` revision notes before blaming an
  apply. A web UI change by the user can look like your change.
- **Network repairs need a revert guard.** For a change that can cut your own path, arm a timed
  revert first, apply detached, verify, and only then cancel the revert.
- **Inspect pfSense boot environments with `bectl mount <BE> <tmpdir>` only.** Never run
  `zfs mount` on `pfSense/ROOT/*`: the mountpoint is `/`, and on 2027-01-01 `zfs mount -O` laid an
  old root over the live one and cut SSH and the web GUI.

## 10. Parked projects: read the register often
Some work is parked, not abandoned, and its only copy can be an unmerged branch. The register is
`docs/projects/README.md`. Read it at the start of every session, each time you re-anchor (section 5), and
before any task that touches a listed area. If a task touches one, tell the user first. Never delete the
branch of a parked project.
