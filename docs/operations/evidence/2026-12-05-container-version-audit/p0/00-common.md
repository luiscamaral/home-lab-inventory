# Common brief for all P0 workers (read fully before acting)

You are a specialist worker agent. A coordinator agent (`inv-container-version-updates`, pane `w8:p1`) manages you.
The user wants the **P0 items** of the 2026-12-05 container audit fixed now. Audit evidence:
`docs/operations/evidence/2026-12-05-container-version-audit/README.md` and `update-priority-list.md` (read both).

## Rules you must follow (no exceptions)
1. Read `.claude/operating-rules.md`, `AGENTS.md`, `CLAUDE.md` and `docs/projects/README.md` first.
2. RULE #1: worktree from fresh `origin/main` (`git fetch && git worktree add -b <type>/<topic> .worktrees/<topic> origin/main`),
   change the declarative source, run local checks and a plan or dry run, commit, push, open a PR to `main`
   (apply targets, expected diff, rollback in the body), wait for ALL required checks green, squash-merge
   (`gh pr merge --squash --admin`, never with a failing check), then apply ONLY from a clean detached checkout of merged `main`
   and ONLY this PR's diff (`-target`; report other drift). Verify the live result and post evidence on the PR.
   The local `main` checkout at the repo root is stale. Never work in it.
3. Portainer Terraform state is local. Use `-state=<repo root>/terraform/portainer/terraform.tfstate`. Back it up first
   (copy next to it with a timestamp suffix). Run `terraform init` in the apply checkout.
4. **Apply lock (the state file is single-writer).** Before any `terraform apply` or `scripts/portainer-redeploy.py`:
   `mkdir /tmp/inventory-portainer-apply.lock` (atomic). If it exists, wait and retry every 30 s.
   Put your agent name in `/tmp/inventory-portainer-apply.lock/owner`. Remove the directory the moment your apply and verification end.
5. Destructive or host-level actions (`docker rm -f`, stopping a stack with data, data migration cut-over, deleting data/volumes,
   reboot) need explicit user approval first. Ask the coordinator with a `NEEDS-APPROVAL:` message (format below). Do not act until
   the coordinator replies `APPROVED:` for that exact action. Always state: what, why, downtime, rollback, backup taken.
6. Golden rule: nothing billable, and no new cloud-type resource (cloud project, SaaS account, API key, OAuth client, domain,
   tunnel, paid plan) without explicit user acceptance. Self-hosted containers from public registries are fine. Nothing paywalled,
   not even a free tier (project rule). If you think you need something that may qualify, stop and ask the coordinator.
7. Secrets: Vault only (`http://192.168.59.25:8200` direct address if the DNS name flaps). Never print secrets or write them
   into files, logs, PRs or evidence. Redact before saving.
8. Never resend a write after a timeout. Read the live state first.
9. Evidence first: save evidence under `docs/operations/evidence/2026-12-05-<topic>/` (collection time, source, command, scope,
   output; separate observation / hypothesis / unknown). State what you did not check. Do not present old data as live.
10. Docs and PR text: plain, short English (see the `write-simple-english` skill). Run `se_lint` on markdown you write.
    Conventional commits (see `COMMIT_CONVENTIONS.md`). Run pre-commit.
11. Other agents work in this repo and on the same hosts (calibre updates, minio-drive-flapping, nas work). Do not touch their
    branches, worktrees or panes. Do not delete any branch. Keep your worktree until the coordinator says clean up.
12. Parked project `custom-login-portal` touches Keycloak/portal. Do not merge or modify it. Tell the coordinator if you overlap.

## Reporting protocol (the coordinator polls your pane every few minutes)
Keep messages short. Use these prefixes, one per message, on their own line:
- `STATUS: <one line>` progress at each milestone (plan written, PR opened, checks green, merged, applied, verified).
- `DECISION-NEEDED: <question> | options: A=..., B=... | my recommendation: ...` when you need a design decision.
  The coordinator answers fast. Do not stall: do other work while you wait.
- `NEEDS-APPROVAL: action=... why=... downtime=... rollback=... backup=...` for rule 5.
- `BLOCKED: <what> | tried: ...` when stuck.
- `DONE: <PR links, live verification summary, evidence path, leftovers>` when finished.
If the coordinator sends you guidance, follow it and acknowledge with `STATUS:`.

## Live facts (collected 2026-12-05T01:16Z to 02:10Z by the coordinator, read-only)
- Hosts: `ssh dockermaster` (dm, VM120), `ssh dockerserver-1` (ds-1, VM123), `ssh dockerserver-2` (ds-2, VM124), `ssh nas`
  (Docker at `/usr/local/bin/docker`, no sudo). Docker 29.x on VMs, 24.0.2 on NAS. Sudo askpass: see `CLAUDE.md`.
- Stacks are Terraform-managed Portainer stacks: `terraform/portainer/stacks/*.yml|*.tftpl`, `stacks.tf`.
- Watchtower scheduled updates were fixed by PR #223 (merged 2026-12-04) and ran on both hosts at 18:27 and 18:31 MST.
  Containers labelled `watchtower.enable=true` that use `:latest` will now update on their own at the next run.
