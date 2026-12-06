# Brief: P0-3 Keycloak DB off `bitnamilegacy` (agent name `p0-keycloak-db`)

## Situation
- Keycloak is the SSO for the lab. Two Keycloak nodes (`keycloak` on dm, `keycloak-2` on ds-1, JDBC_PING clustering) use a 2-node PostgreSQL HA pair:
  `keycloak-db-0` on dm (192.168.59.44, `terraform/portainer/stacks/keycloak-db-0.yml`) and `keycloak-db-1` on ds-1 (192.168.59.54, `keycloak-db-1.yml`),
  image `bitnamilegacy/postgresql-repmgr:17.6.0` (repo frozen since 2025-08-27, no more patches). PGDATA is on local disk
  (`/var/lib/keycloak-ha/db-0` and `db-1`), uid 1001. repmgr gives streaming replication and auto-failover.
  Keycloak connects with `jdbc:postgresql://192.168.59.44:5432,192.168.59.54:5432/keycloak?targetServerType=primary&loadBalanceHosts=false` (see `stacks/keycloak.yml`, `keycloak-2.yml`).
  `postgres-exporter-keycloak-db-0/1` scrape the nodes. Secrets in Vault via `terraform/portainer/vault.tf` (names: see the stack files; never print values).
- Read: `docs/ha-architecture.md`, `docs/keycloak-security.md`, `terraform/portainer/stacks/keycloak*.yml`, memory notes in the stack comments (cold-DR caveat, wal_sender_timeout=0).
- Which node is primary now? Check live (`repmgr cluster show` inside the container, read-only) before anything else.
- Keycloak itself is P1 (26.3.5 to 26.8.2) and is **not** your job. Do not change Keycloak images. Your job is the database layer only. The Keycloak upgrade later needs a good DB backup
  from you, so produce and test one.

## Goal
Move the HA pair off the frozen Bitnami legacy image to something maintained and free, keeping HA and zero loss of Keycloak data.
1. Read the current state and take a verified logical backup (`pg_dump -Fc` of `keycloak`, plus `pg_dumpall --globals-only`) stored OFF the DB hosts
   (e.g. NFS backup dir used by other stacks; check `docs/` for the backup convention) and test restore into a scratch container. Keep the dump out of git. No secrets in logs.
2. Evaluate options (read current docs yourself). Candidates: (a) official `postgres:17` image with native streaming replication (replication slot, `pg_basebackup`) and
   client-side primary selection already in the JDBC URL, with failover done by a documented promote script; (b) a small custom image built from the official `postgres:17` + the
   PGDG `postgresql-17-repmgr` package, pushed to Zot as `homelab/postgres-repmgr` (see `docs/zot-registry.md`, `scripts/` for how other custom images are built/pushed),
   keeping repmgr auto-failover; (c) Patroni (needs a DCS such as etcd: check if it is worth it for 2 nodes; likely not).
   Judge on: maintenance, free licence, failover behaviour with only two nodes (split-brain risk, witness), operational simplicity, migration effort and downtime, restore time.
   Postgres major stays 17 (no major upgrade in this task). Pin to a current 17.x patch (check Docker Hub; 17.12 at the time of the audit).
3. Send `DECISION-NEEDED` with your recommendation. Coordinator default if no reply in 10 minutes: pick (b) if it is robust and testable, otherwise (a).
4. Implement via IaC (new image/stack definition, env, healthchecks, monitoring/alerts, docs, `docs/ha-architecture.md` update). Migration plan: rolling, one node at a time.
   Preferred shape: build the new standby on a fresh PGDATA from a base backup of the current primary, then promote/switch in a planned step, then rebuild the old node. Alternative: logical dump/restore
   into the new image with a short maintenance window. Choose the one with proven rollback. Keep the old data directories intact (rename, do not delete) until the user approves.
5. Rehearse first on scratch containers on a host (separate names, separate ports/IPs, no impact on live nodes). Record the rehearsal output.
6. Check the live side of the link, not only your side: Keycloak must log in after each step (admin console and a real OIDC login, e.g. Grafana, `https://grafana.cf.lcamaral.com`). Verify both Keycloak nodes reconnect. Check `postgres-exporter` and alerts.

## Approval gates (use `NEEDS-APPROVAL`)
- Before touching either live DB container (each node separately), with expected downtime (should be zero or seconds for Keycloak with the other node primary).
- Before any switchover of the primary role.
- Before removing/renaming old data directories.
Research, the backup (read-only on the DB), scratch rehearsal, PRs and merging may proceed without asking.

## Done when
Both nodes on the new maintained image, replication healthy (`pg_stat_replication`, lag 0), failover tested (planned), Keycloak and SSO logins verified, backup/restore documented and tested,
docs and inventory updated, evidence saved, `DONE:` sent. Leave Keycloak image untouched.
