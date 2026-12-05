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

Alert rules came in PR #241. They stayed out of the first PR, because `prometheus` had unapplied drift from #232.
`promtool check rules` passed (50 rules). `promtool test rules` passed with
[keycloak-db-rules.test.yml](keycloak-db-rules.test.yml): two primaries, no standby, node down.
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
- Logins at 03:50Z: [sso-login-step1.txt](sso-login-step1.txt). Script: [sso-login-test.py](sso-login-test.py).
  The test talks to each node by its own IP. First it runs an admin console PKCE login as `admin`.
  It checks the code, the token and one admin API call. Then it runs a Grafana OIDC login through
  `grafana.cf.lcamaral.com` with a throw-away homelab user. All passed on both nodes.
  The test users were deleted in Keycloak and Grafana (0 left of each, checked).
- The old Bitnami folder `/var/lib/keycloak-ha/db-0` is untouched.

### Alerts (PR #241)

- Applied 03:58Z to 04:01Z from clean `main` 8c16001, with `-target` on `portainer_stack.prometheus` and
  `portainer_stack.prometheus_2`. A `configs:`-only change does not recreate the container.
  So `scripts/portainer-redeploy.py` ran for each stack after the apply.
- Both replicas list `KeycloakDBNodeDown`, `KeycloakDBPrimaryCountWrong` and `KeycloakDBStandbyNotStreaming`,
  health ok, inactive.

### Stability of step 1

04:02Z and 06:13Z: db-0 up since 03:47:53Z with 0 restarts, streaming, 0 bytes behind. `max_over_time` of its
replication lag over 15 minutes was 0. No KeycloakDB alert firing.

### Step 2: switchover and keycloak-db-1 on the new image (PR #240)

- Approved by the coordinator at about 06:16Z. Applied from clean `main` 42a52b3.
- Before: dump `keycloak-20261205T061704Z.dump` (247265 bytes), taken with `gosu postgres pg_dump` in the new
  image (this checks the README backup command). State backup `terraform.tfstate.backup-*-p0-keycloak-db-step2`.
  Apply lock taken. The plan had only `portainer_stack.keycloak_db_1`.
- 06:17:43Z `docker stop -t 60 keycloak-db-1` (Bitnami primary, clean stop).
- 06:18:20Z `keycloak-db-0` is primary (repmgrd promotion). Write stop: 37 s, the same as in the rehearsal.
- 06:18:23Z login test on both Keycloak nodes: all pass,
  [sso-login-step2-after-promotion.txt](sso-login-step2-after-promotion.txt).
- 06:18:40Z `terraform apply -target=portainer_stack.keycloak_db_1`. 06:19:00Z the node found primary
  `192.168.59.44` and cloned. 06:19:03Z registered as node 1001, repmgrd running.
- Checks at 06:19Z: `repmgr cluster show`: db-0 primary, db-1 standby (upstream db-0), timeline 5. No node record
  holds a password now. `pg_stat_replication` on db-0: `keycloak-db-1 streaming async 0`. Slot `repmgr_slot_1001`
  active. All 88 `keycloak` tables have equal row counts on both nodes. Prometheus: `pg_up=1` on both,
  `pg_replication_is_replica` db-0=0, db-1=1. No KeycloakDB alert.
- 06:19:43Z login test on both Keycloak nodes: all 13 checks pass,
  [sso-login-step2-after-rebuild.txt](sso-login-step2-after-rebuild.txt). Test users deleted.
- Plan after the apply for `keycloak_db_0`, `keycloak_db_1`, `prometheus`, `prometheus_2`: No changes.
- The old Bitnami folders `/var/lib/keycloak-ha/db-0` (dm) and `/var/lib/keycloak-ha/db-1` (ds-1) are untouched.

### Stability of step 2

06:35Z, 16 minutes after the rebuild: both nodes healthy, 0 restarts, 0 `ERROR` or `FATAL` log lines since the
switch. db-0 primary, db-1 streaming, 0 bytes behind. `max_over_time` of the db-1 lag over 15 minutes was 0.
No KeycloakDB alert fired in the last 20 minutes. The 37 s switchover stayed below the `for` windows.

## Mistakes made during this work (all repaired)

1. **Root checkout.** At about 03:30Z a wrong `cd` ran `git add -A` and pre-commit against the stale root
   checkout. It staged 129 untracked files of another session and a submodule pointer, and the hooks rewrote
   20 files. No commit was made. The 20 files were restored from the index (blob hashes checked) and everything
   was unstaged. The rewritten copies are in `/tmp/kcdb-rootcheckout-hookmodified-20261205T033614Z` on the Mac.
2. **Probe IP.** At about 06:16Z a write-probe container got `192.168.59.60` on dm without a check. That address
   belongs to `nomad_admin` on ds-2. The probe ran about 1 minute and was removed before the switchover.
   `nomad_admin` answered ping through the gateway right after (0% loss). The switchover ran without a probe.
3. **Broken links.** `.gitignore` drops `*.log`, so the rehearsal logs of #233 did not land. #240 added them as `.txt`.

### Old Bitnami folders removed

- Approved by the user (through the coordinator) at about 06:48Z, for these two paths only.
- 06:49Z checks first: both nodes healthy, 0 restarts, db-1 streaming 0 bytes behind. No container mounted the
  old folders. Sizes: dm `db-0` 76 MB, ds-1 `db-1` 220 MB.
- Fresh dump `keycloak-20261205T064945Z.dump` (250571 bytes). `sha256sum -c` OK for the dump and the globals.
  `pg_restore --list` shows 88 table data entries.
- Removed with `sudo -A rm -rf` on the exact paths `/var/lib/keycloak-ha/db-0` (dm) and
  `/var/lib/keycloak-ha/db-1` (ds-1). Only `db-0-pg17` and `db-1-pg17` remain in `/var/lib/keycloak-ha/`.
- 06:49:56Z after: both nodes healthy, 0 restarts, cluster show unchanged, db-1 streaming 0 bytes behind.
  Login test: all 13 checks pass, [sso-login-after-folder-removal.txt](sso-login-after-folder-removal.txt).

## Left for the user

- Split-brain protection and scheduled backups: options and recommendations in
  [2026-12-05-keycloak-db-options.md](../../2026-12-05-keycloak-db-options.md).
- The postgres-exporter stack files still say "Bitnami" in comments. A change there changes the stack content.
  That needs an apply, so it waits for the next exporter update (P3 item 28). The `stacks.tf` comments are fixed.
