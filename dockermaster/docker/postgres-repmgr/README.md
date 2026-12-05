# homelab/postgres-repmgr

The image of the Keycloak database pair, `keycloak-db-0` (dockermaster, `192.168.59.44`) and
`keycloak-db-1` (dockerserver-1, `192.168.59.54`). Stacks: `terraform/portainer/stacks/keycloak-db-*.yml`.

It replaced `bitnamilegacy/postgresql-repmgr:17.6.0`. That repo gets no updates since 2025-08-27.

## What is in it

| Part | Source | Licence |
| --- | --- | --- |
| PostgreSQL 17.12 | official `postgres:17.12-bookworm`, pinned by digest | PostgreSQL |
| repmgr 5.5.1 | PGDG package `postgresql-17-repmgr` | GPL-3 |
| Start-up logic | `pg-repmgr-entrypoint.sh` (this folder) | ours |
| Server settings | `postgresql.conf`, `pg_hba.conf` (this folder) | ours |

The base is Debian bookworm on purpose. Bookworm has glibc 2.36, like the Bitnami image. A physical copy of
the data then keeps the same collation rules, so the text indexes stay valid. A move to trixie (glibc 2.41)
needs a dump and restore, not a clone.

Changes from the Bitnami setup:

- `wal_log_hints = on`. A failed primary can now rejoin with `pg_rewind` instead of a full clone.
- `pgaudit` is no longer loaded. It was in Bitnami's preload list, but no `pgaudit` extension or setting was in use.
- Logs go to `docker logs`, not to a file inside the container.
- Passwords are not in the repmgr node records. They live in `~postgres/.pgpass` inside the container.
- uid 999 (`postgres` in the image) owns PGDATA. Bitnami used uid 1001.

## Start-up logic

The entrypoint decides the role before it starts postgres. It never starts a second or an empty primary.

| PGDATA | Partner state | Action |
| --- | --- | --- |
| empty | a partner is primary | `repmgr standby clone`, start, register |
| empty | no primary reachable | wait `REPMGR_PRIMARY_WAIT_SECONDS` (300), then exit 1 |
| empty | none, and `REPMGR_BOOTSTRAP_PRIMARY=true` | `initdb`, create roles and databases, start as primary |
| has `standby.signal` | any | start as standby |
| was a primary | a partner is primary now | `repmgr node rejoin --force-rewind`. If it fails, exit 1 |
| was a primary | no partner is primary | start as primary |

Then postgres and `repmgrd` run side by side. If either one exits, the container exits, and
`restart: unless-stopped` starts it again. `repmgrd` promotes the standby when the primary fails 3 checks,
5 seconds apart. In the rehearsal, writes stopped for 34 to 37 seconds per failover.

## Daily checks

```bash
ssh dockermaster 'docker exec keycloak-db-0 gosu postgres repmgr -f /etc/repmgr/repmgr.conf cluster show'
ssh dockerserver-1 'docker exec keycloak-db-1 gosu postgres psql -h 127.0.0.1 -U postgres -XAtc \
  "select application_name, state, pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) from pg_stat_replication"'
```

Run the second command on the primary. Prometheus alerts: `KeycloakDBNodeDown`, `KeycloakDBPrimaryCountWrong`,
`KeycloakDBStandbyNotStreaming` (`terraform/portainer/locals.tf`) and `KeycloakDBRepmgrLagPersistent`
(`thanos-rules.yml`).

## Runbook

**Planned switchover.** Stop the primary container (`docker stop -t 60 <node>`). repmgrd on the standby
promotes it after about 30 seconds. Start the old primary again. It rejoins as a standby through `pg_rewind`.
Keycloak finds the new primary through its multi-host JDBC URL.

**Node fails to start after a failover** (`node rejoin failed` in the log). The old primary cannot rewind.
Stop the container and move its data folder aside. Do not delete it.

Then create an empty folder with the same path and start the container. It clones a fresh copy from the primary.

**Both nodes lost (cold DR).** On one node only, set `REPMGR_BOOTSTRAP_PRIMARY=true` and start it on an
empty folder. It creates an empty cluster with the `keycloak` database. Restore the latest dump (see below).
Set the flag back to `false`. Then start the other node on an empty folder. It clones itself.

**Backup.** Run on either node. The standby is fine and keeps load off the primary.

```bash
ssh dockermaster 'set -e; TS=$(date -u +%Y%m%dT%H%M%SZ); D=/nfs/dockermaster/docker/keycloak-ha/backups; umask 077
  docker exec keycloak-db-0 gosu postgres pg_dump -h 127.0.0.1 -U postgres -Fc -d keycloak > $D/keycloak-$TS.dump
  docker exec keycloak-db-0 gosu postgres pg_dumpall -h 127.0.0.1 -U postgres --globals-only > $D/globals-$TS.sql
  cd $D && sha256sum keycloak-$TS.dump globals-$TS.sql > SHA256SUMS-$TS'
```

The folder is on the NAS and has mode 700. The globals file holds password hashes. Never copy it into git.

**Restore test.** Start a scratch `postgres:17.12-bookworm` container with `--network none`. Load the globals
file, create the `keycloak` database, run `pg_restore`, and compare the row counts of every table with the
live database. The steps used on 2026-12-05 are in
`docs/operations/evidence/2026-12-05-keycloak-db-migration/README.md`.

**Rollback to the Bitnami image.** Set `REPMGR_CONNINFO_PASSWORD=true` on the node that stays primary and
apply. The Bitnami image reads the password from the node record when it registers, so it needs this.
Then point the other node's stack back to the Bitnami image with an empty folder owned by uid 1001.
It clones from the primary. The rehearsal proved this path (step RB).

## Build and push

Build after the merge, from a clean checkout of `main`, before the apply that uses the tag:

```bash
export VAULT_ADDR=http://192.168.59.25:8200 VAULT_TOKEN=$(security find-generic-password -w -a lamaral -s vault-root-token)
dockermaster/docker/postgres-repmgr/build-push.sh dockermaster
```

The script refuses to overwrite a tag. For a change, raise the `-rN` suffix in `build-push.sh` and in both stacks.
For a new PostgreSQL 17 patch, change the `FROM` digest and the tag.

The file is named `Containerfile` on purpose. The `build-images.yml` and `build-multi-type-images.yml`
workflows push every `Dockerfile` to ghcr.io, and this image must stay in zot.

## Rehearsal

`rehearse.sh` runs the whole migration and the failover tests on scratch containers on one Docker host.
It uses a private bridge network and throw-away passwords, and touches no live node:

```bash
ssh dockermaster 'bash -s' < rehearse.sh   # after copying the folder and building a local tag
```

Run it again after any change to the entrypoint or the settings.
