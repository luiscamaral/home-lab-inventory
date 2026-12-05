# Keycloak DB pair off `bitnamilegacy`, 2026-12-05

- Task: P0-3 of the [container audit](../2026-12-05-container-version-audit/update-priority-list.md).
- Agent: `p0-keycloak-db` (pi), for the coordinator `inv-container-version-updates`.
- Times are UTC. Passwords are redacted in every file here.

## Scope

Checked: the containers `keycloak-db-0` (dm) and `keycloak-db-1` (ds-1), their repmgr state, PostgreSQL
settings, Prometheus series for `job="postgres"`, the NAS backup folder.
Not checked in this step: Keycloak itself (not changed), the postgres-exporter config (not changed),
CVE advisories for the Bitnami image.

## Direct observations before any change

Source: [live-state-before.md](live-state-before.md), collected 2026-12-05T02:38Z and 03:25Z, read-only.

- `keycloak-db-1` (ds-1) is the **primary**. `keycloak-db-0` (dm) is a streaming standby, 0 bytes behind.
  Timeline 4. Slot `repmgr_slot_1000` is active.
- PostgreSQL 17.6 on Debian 12 (glibc 2.36). repmgr extension 5.5.
- `data_checksums=off` and `wal_log_hints=off`, so `pg_rewind` was not possible on the Bitnami pair.
- `shared_preload_libraries = repmgr, pgaudit`, but no `pgaudit` extension or setting is in use.
- The `keycloak` database is 13 MB. All databases use `en_US.UTF-8`.
- The repmgr node records and `primary_conninfo` hold the repmgr password in clear text (Bitnami design).
- No Prometheus alert covered "node down", "no primary" or "two primaries". Only a 6-hour lag rule existed.

## Backup (step 1)

| Item | Value |
| --- | --- |
| Taken | 2026-12-05T02:39:36Z, from the standby `keycloak-db-0` (lag 0), read-only |
| Command | `pg_dump -Fc -d keycloak` and `pg_dumpall --globals-only`, run with the container's own 17.6 binaries |
| Stored | `/nfs/dockermaster/docker/keycloak-ha/backups/` on the NAS (off both DB hosts), folder mode 700, files 600 |
| Files | `keycloak-20261205T023936Z.dump` (243000 bytes), `globals-20261205T023936Z.sql`, `SHA256SUMS-20261205T023936Z` |
| SHA-256 of the dump | `74fd4184e113a7afeb5b8f2046c93b23ba5aa3e024dc04de692d8550b3c09196` |

Restore test, 2026-12-05T02:41Z on dm: scratch container `postgres:17.12-bookworm` with `--network none`.
The globals loaded, `pg_restore --exit-on-error` passed in 2.7 s, 88 tables. The row counts of all 88 tables
matched the live standby exactly (`diff` empty). The dump also loaded into the scratch Bitnami pair and into a
node bootstrapped by the new image (rehearsal).

## Option choice (step 2)

| Option | Result |
| --- | --- |
| A. official `postgres:17` + streaming replication + manual promote | Simple, but it drops the automatic failover that carried SSO in the 2026-06-14 NFS incident. |
| **B. official `postgres:17.12-bookworm` + PGDG repmgr + own entrypoint** | **Chosen.** repmgr is maintained (v5.5.2, 2026-11-30, GPL-3). Same extension version (5.5) and glibc as live, so new nodes join the live cluster by clone. No dump and restore. |
| C. Patroni + etcd | Needs a 3-node DCS for a 2-node, 13 MB database. Too heavy. |

`DECISION-NEEDED` went to the coordinator at about 02:45Z with B as the recommendation. B is also the
coordinator's default.

Split-brain risk stays the same as before: 2 nodes, no witness. A repmgr witness on ds-2 is a possible
follow-up.

## Rehearsal (step 5)

All on dm, on scratch containers `kcdb-reh-*`, an `--internal` bridge network `10.250.250.0/24` and
throw-away passwords. Live nodes were not touched.

- [rehearsal-iterations.txt](rehearsal-iterations.txt): the first runs, with three bugs found and fixed.
- [rehearsal-final.txt](rehearsal-final.txt): one clean run of `rehearse.sh` with the final image, 03:20Z to 03:25Z.

Bugs found and fixed before any live change:

1. `pg_rewind` failed after a crash. Its crash-recovery step runs postgres with PGDATA only, and the config
   was outside PGDATA. Fix: `PGDATA/postgresql.conf` holds one `include` line to the image config.
2. `pg_rewind` then removed that file, because the source node did not have it. Fix:
   `repmgr node rejoin --config-files=postgresql.conf`. In both cases the node refused to start as a
   second primary, so the fail-closed rule held.
3. The bootstrap path called `repmgr primary register` while postgres listened on 127.0.0.1 only. Fix: the
   main start-up registers the node after the real start.
4. Rollback: a Bitnami node failed to register against a new-image primary, because Bitnami reads the
   password from the node record. Fix: opt-in `REPMGR_CONNINFO_PASSWORD=true`. Proven in step RB.

Final run results:

| Step | Result |
| --- | --- |
| R3 new db-0 clones from the Bitnami primary | standby in 17 s, streaming, lag 0 |
| R4 stop the Bitnami primary | new db-0 promoted after 37 s |
| R5 new db-1 on an empty folder | cloned and streaming in 3 s |
| F1 `docker kill` of the primary, then start it | other node promoted after 37 s. Old primary rejoined by `pg_rewind` |
| F2 `docker stop` of the primary, then start it | promoted after 37 s, rejoined by `pg_rewind` |
| Z zero loss | 89 acknowledged writes, 0 missing. Write gaps 34 s, 36 s and 37 s |
| C cold restart of both | the old primary came back as primary, the standby as standby |
| X empty PGDATA, no primary | exit code 1, no empty primary started |
| RB rollback drill | a Bitnami node cloned from the new primary and streamed, all rows present |

Alert rules (follow-up PR, kept out of the first PR because `prometheus` has unapplied drift from #232):
`promtool check rules` passed (50 rules), and `promtool test rules` passed with
a unit test file (added with the follow-up PR) (two primaries, no standby, node down).
The three new expressions return no alert on the live Prometheus at 03:10Z (1 primary, 1 streaming standby).

## Live migration

Each live step waited for `APPROVED:` from the coordinator.

### Step 1: keycloak-db-0 (standby) on the new image

- Approved by the coordinator at about 03:47Z. Applied from clean `main` 90d22a5 (#233 and #236).
- Image `zot.d.lcamaral.com/homelab/postgres-repmgr:17.12-repmgr5.5.1-r1`, digest
  `sha256:571f6426903e5253bbb878f69ae9a9821516ff427d1037878fae546eb16487be`, built by `build-push.sh` on dm.
- Before: fresh dump `keycloak-20261205T034511Z.dump` (244398 bytes), state backup
  `terraform.tfstate.backup-20261205T034745Z-p0-keycloak-db`, apply lock taken, no terraform process running.
- Plan: only `portainer_stack.keycloak_db_0`, updated in place. Applied 03:47:52Z.
- 03:47:54Z the node found primary `192.168.59.54` and cloned. 03:47:58Z it registered as node 1000 and
  repmgrd started.
- Checks at 03:48Z: `repmgr cluster show` lists db-0 standby (upstream db-1) and db-1 primary, timeline 4.
  `pg_stat_replication` on db-1: `keycloak-db-0 streaming async, 0 bytes behind`. Slot `repmgr_slot_1000` active.
  Row counts of all 88 `keycloak` tables equal on both nodes. Prometheus: `pg_up=1` for both nodes, `up=1`,
  `pg_replication_is_replica` db-0=1, db-1=0. The exporter logged the new server version 17.12.0.
- Logins at 03:50Z, [sso-login-step1.txt](sso-login-step1.txt), script [sso-login-test.py](sso-login-test.py).
  On each node, reached by its own IP: an admin console PKCE login as `admin` (code, token, admin API call), and a
  Grafana OIDC login through `grafana.cf.lcamaral.com` with a throw-away homelab user. All passed on both nodes.
  The test users were deleted in Keycloak and Grafana (0 left of each, checked).
- The old Bitnami folder `/var/lib/keycloak-ha/db-0` is untouched.
