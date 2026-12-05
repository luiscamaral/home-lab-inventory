# Keycloak DB pair: options for split-brain protection and scheduled backups

- Date: 2026-12-05. Author: agent `p0-keycloak-db`.
- Status: options only. Nothing here is built or applied. Each choice needs its own PR and approval.
- Context: the pair moved to `homelab/postgres-repmgr` on 2026-12-05
  ([evidence](evidence/2026-12-05-keycloak-db-migration/README.md),
  [runbook](../../dockermaster/docker/postgres-repmgr/README.md)).

## Facts this document builds on

- Two data nodes: `keycloak-db-0` (dm, `192.168.59.44`) and `keycloak-db-1` (ds-1, `192.168.59.54`).
  repmgrd promotes the standby after 3 failed checks, 5 s apart. A planned switchover stopped writes for 37 s.
- The `keycloak` database is about 13 MB. A `pg_dump -Fc` is about 250 kB and takes under 2 s.
- repmgr 5.5.1 in the image has all the settings used below. The binaries were checked on 2026-12-05:
  `witness register`, `primary_visibility_consensus`, `failover_validation_command` and the `child_nodes_*`
  settings. `child_nodes_connected_include_witness` is one of them.
- dm, ds-1 and ds-2 are VMs. If they share one Proxmox host, a host failure stops all of them, and no option
  below helps with that. The options only help with a failed VM, container or network path.
- Prior art in this repo: the `zot-meta-backup` sidecar (`docs/zot-registry.md`). It writes nightly copies to the
  NAS and exports `*_last_success_timestamp_seconds`. It has a "stale" and a "down" alert.

## (a) Split-brain protection

### The risk today

With two nodes, a standby that loses its link to the primary cannot tell "the primary is dead" from "I am cut
off". It promotes itself either way. If the old primary is still alive and some clients still reach it, the pair
has two primaries. Keycloak's JDBC URL lists `.44` first, so the two Keycloak nodes can write to different
databases. Later one side's writes are lost when the other node rejoins through `pg_rewind`.

The new alert `KeycloakDBPrimaryCountWrong` fires after 2 minutes in this state. It detects split brain, but it
does not prevent it.

### Options

| Option | What it is | Effort | Risk | Behaviour on failure |
| --- | --- | --- | --- | --- |
| A1. Keep as is | 2 nodes, automatic failover, the alert | none | split brain on a network cut between dm and ds-1 | fast failover, but two primaries are possible |
| **A2. repmgr witness on ds-2 + visibility consensus + primary self-fencing** | A small PostgreSQL instance on ds-2 that holds only repmgr metadata. The standby promotes only if no other node (witness included) still sees the primary. The primary stops taking writes if it loses both the standby and the witness. | medium: a `witness` mode in the entrypoint (about 40 lines), a new stack on ds-2, one free IP, a rehearsal update | low. The logic is stock repmgr. The fencing command needs a careful test | dead primary: failover as today. Cut-off standby: no promotion. Cut-off primary: it fences itself, and the standby promotes |
| A3. Third data node on ds-2 | A full standby on ds-2 instead of a witness | medium: the same image and stack pattern as db-0/db-1 | low. It adds disk and memory use on ds-2 | majority view like A2, plus a third copy of the data |
| A4. Patroni + etcd (3 members) | Replace repmgr with Patroni, which uses a consensus store | high: new image, new etcd cluster, new runbook, migration | medium. Many new parts for a 13 MB database | strongest guarantees (leader lease, auto fencing) |
| A5. Manual failover only | `failover=manual`. A person promotes the standby | low | no split brain, but longer outages | SSO is down until someone acts |

### How A2 works in detail

- The witness is a separate PostgreSQL 17 instance with a `repmgr` database. It is not a replica.
  `repmgr witness register -h <primary>` adds it. repmgrd on the witness copies the node table from the primary
  every `witness_sync_interval` seconds.
- On the standby: `primary_visibility_consensus=true`. Before it promotes, repmgrd asks the other nodes whether
  any of them still sees the primary. If the witness still sees it, the standby stays a standby.
- On the primary: `child_nodes_connected_min_count=1`, `child_nodes_connected_include_witness=true` and a
  `child_nodes_disconnect_command`. If the primary sees neither the standby nor the witness for
  `child_nodes_disconnect_timeout` seconds (for example 30), the command fences it. A safe fence is
  `ALTER SYSTEM SET default_transaction_read_only = on; SELECT pg_reload_conf();`. That blocks new writes without
  stopping the server, and an operator can undo it with one statement. A stop of postgres is the harder fence.
  The fence must clear itself when the node rejoins as a standby, so the entrypoint resets it at start-up.
- If both the standby and the witness lose the primary, the standby promotes as today.
- Placement: the witness goes on ds-2. It is the third VM, with no data node and no Keycloak node.
- Lesson from 2026-12-05: check a macvlan IP on all three hosts and with a ping before you use it.
  `192.168.59.60` looked free and was not.

### Recommendation for (a)

**A2: a witness on ds-2 with visibility consensus and the read-only fence.** It removes the main split-brain
path for little cost. It keeps automatic failover. It uses only stock repmgr features that are already in the
image. If a third copy of the data is wanted later, A3 is the next step. A4 is too heavy for this database.
Before the live change, rehearse with `rehearse.sh` plus three new cases: standby cut off, primary cut off,
witness down.

## (b) Scheduled backups

### Requirements

- At least one dump a day of `keycloak` (`pg_dump -Fc`) and the globals (`pg_dumpall --globals-only`).
- Stored off both DB hosts: `/nfs/dockermaster/docker/keycloak-ha/backups/` on the NAS (mode 700). The NAS is
  already backed up by Synology Hyper Backup.
- Retention: 14 daily and 8 weekly dumps. At about 250 kB each, this is under 10 MB.
- A checksum file per dump, and an automatic restore test.
- An alert when there is no good backup for 36 hours, and when the job itself is gone.
- Declared in the repo (IaC), applied through the normal PR flow. No secret in files.

### Options

| Option | How | IaC path | Alert path | Effort | Notes |
| --- | --- | --- | --- | --- | --- |
| **B1. Sidecar container** | A `keycloak-db-backup` service, for example in the `keycloak-db-0` stack or its own stack on dm. It uses the `homelab/postgres-repmgr` image (same `pg_dump` version) and a small loop script: dump, checksum, rotate, daily restore test | Terraform stack (exists) | it serves `keycloak_db_backup_last_success_timestamp_seconds` on a small HTTP port, scraped by Prometheus. Alerts `KeycloakDBBackupStale` and `KeycloakDBBackupDown` | medium | Same pattern as `zot-meta-backup`. Needs the `postgres` password from Vault through the stack env, like the DB stacks today |
| B2. Rundeck job | A job in `rundeck/jobs/` runs `docker exec keycloak-db-0 gosu postgres pg_dump ...` over SSH on a schedule | `rundeck/jobs/*.yaml` + API import (exists) | needs a push of a metric or a "job failed" notice. Rundeck has no Prometheus metric for one job today | low to medium | Rundeck runs on ds-1 with its own Postgres. If Rundeck is down, backups stop with no alert unless a metric is added |
| B3. Host cron | A cron file on dm | none today. It needs a new `hosts/<host>/etc/cron.d` sync | node_exporter textfile collector | medium (new IaC surface) | The rules forbid hand-placed cron. It adds a new sync tool for one job |

### Restore test (for B1)

Once a day after the dump, the sidecar starts a throw-away PostgreSQL in its own container (`initdb` in a tmpfs,
port bound to 127.0.0.1). It loads the globals, runs `pg_restore`, and compares the table count and the row count
of `user_entity`, `client` and `realm` with the live standby. It exports `..._restore_test_ok` (0 or 1) and the
time of the last good test. A failed test fires a warning alert. The live DB sees only reads.

### Where it reads from

From the standby, with the multi-host URL `host=192.168.59.44,192.168.59.54 target_session_attrs=prefer-standby`.
That keeps load off the primary, and it still works when one node is down.

### Recommendation for (b)

**B1: a sidecar container**, the same pattern as `zot-meta-backup`. It is IaC through the existing Terraform
stack path. It has its own metrics and alerts. It does not depend on Rundeck, and it runs the restore test every
day. Put it in its own small stack on dm (`keycloak-db-backup`), not in a DB stack. Then a change to it never
recreates a database container.

The manual commands in the runbook stay as the fallback.

## Order of work

1. B1 first. A missing backup is a bigger risk than a rare split brain, and B1 is low risk to build.
2. A2 second, after a rehearsal. The live change restarts each data node once for the new repmgr settings.
   It also adds the witness stack on ds-2. Each live step needs approval.
