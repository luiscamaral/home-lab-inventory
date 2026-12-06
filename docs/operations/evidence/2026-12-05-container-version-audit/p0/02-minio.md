# Brief: P0-2 MinIO replacement (agent name `p0-minio`)

## Situation
- Two MinIO sites run `minio/minio:latest`, image built 2025-09-07, version `RELEASE.2025-09-07T16-13-09Z`:
  minio-1 on ds-1 (`terraform/portainer/stacks/minio.yml`, container `minio-minio-1`, 192.168.59.17, data on NFS
  `/nfs/dockermaster/docker/MinIO/minio-data`) and minio-2 on ds-2 (`minio-2.yml`). Site replication between them.
- Upstream community edition stopped shipping images and (as of 2025-10) moved to source-only. The Docker Hub API answers "object not found"
  for `minio/minio` tags. GitHub latest release is `RELEASE.2025-10-15T17-29-55Z`. There is no maintained image to pull from that repo.
  Verify this yourself (Docker Hub, quay.io/minio/minio, GitHub `minio/minio` releases/README, any security advisory fixed after 2025-09-07).
- Size (2026-11-28 evidence): minio-1 27,530 objects 732 GiB. minio-2 10,198 objects 285 GiB. Main use: the Thanos metrics bucket `thanos`
  (sidecars on ds-1, NAS and others, thanos-store, compact, rule). Proxy name `s3.d.lcamaral.com` balances across both sites; public `s3.cf.lcamaral.com`
  and console `minio.cf.lcamaral.com`; console login by Keycloak OIDC (client `minio`, claim `policy`).
- Service accounts and policies: `minio/` dir and `scripts/sync-minio-service-accounts.py`. Vault paths: `secret/homelab/minio`,
  `secret/homelab/thanos/s3`, `secret/homelab/minio/metrics_svcacct`, `secret/homelab/minio/metrics_jwt`.
- Known pain: minio-1's NFS-backed drive goes offline many times a day (NAS network path issue). Evidence:
  `docs/network/evidence/2026-11-28-minio-health-recheck/` (on `origin/main`) and the sibling agent `inv-minio-drive-flapping` (pane `w2:p1`) which works on that.
  Read its evidence. Do NOT fix the NFS path. NFS is the fixed storage architecture (operating rules section 7): never propose moving data off NFS.
- Consumers to find and list (grep the repo, `terraform/portainer/stacks/*`, nginx vhosts `s3.d`, `minio.cf`, Prometheus scrape jobs, Grafana dashboards,
  Vault/Keycloak client). Include objstore configs `objstore-ds1/ds2/nas.yml.tftpl`.

## Goal
Replace the dead image with a maintained, free, self-hosted S3 server and migrate the data and clients, with no loss of Thanos history.
1. Write a decision record (`docs/` + evidence): candidates at minimum: (a) maintained community fork of MinIO that still has the console and IAM
   (check pgsty/minio, OpenMaxIO and similar: last release, signing, image provenance, licence AGPL), (b) Garage, (c) SeaweedFS,
   (d) RustFS, (e) Ceph RGW (likely too heavy). Score on: maintenance activity (last release date, release cadence), S3 compatibility for Thanos
   (multipart, versioning not needed), OIDC/Keycloak console login, service accounts/policies, metrics endpoint for Prometheus, behaviour on NFS-backed storage,
   native replication/HA between two hosts, migration path for ~1 TB over a flaky NFS path, container image available on a public registry (pull-through via
   Zot is available: `zot.d.lcamaral.com`, see `docs/zot-registry.md`), licence cost (no paywall, no free tier, no trial). Read each project's current docs yourself.
2. Send `DECISION-NEEDED` with your ranked recommendation. Coordinator default if you hear nothing for 10 minutes: pick the best-scored option that keeps the
   S3 API + Prometheus metrics + service-account model; prefer the smallest change to the existing clients and IaC.
3. Implement via IaC: new stack(s) in `terraform/portainer/stacks/` (new IPs only after checking `inventory/docker-containers.md` network table and live
   `docker network inspect docker-servers-net`), nginx vhost updates if needed (`dockermaster/docker/compose/nginx-rproxy/vhost.d/`; rproxy redeploy one at a time),
   objstore configs, service-account sync script updates, Prometheus scrape, Grafana, alerts, Vault paths for new keys (read, never print).
4. Migrate in this order: build the new target in parallel with the old (old keeps running) → copy data (use `mc mirror`/`rclone`, throttled, resumable,
   verify counts and sizes/checksums; the NFS path is flaky, so run it from a host where the link is best and expect retries) → point Thanos sidecars/store/compact/rule
   at the new bucket one host at a time → verify uploads and queries (`thanos-store` sees blocks, Grafana long-range panels return history) → keep the old MinIO read-only/stopped
   for a rollback period, **do not delete the old data or containers** until the user approves.
5. Do not touch Thanos compactor concurrency rules: only one compactor may write to a bucket at a time. Stop/hold it during the copy and say how.

## Approval gates (use `NEEDS-APPROVAL`)
- Before the first data copy starts (state size, duration estimate, load on NFS, window).
- Before each client cut-over (Thanos sidecars, store, compact, rule).
- Before stopping or removing either old MinIO.
Everything before those gates (research, PRs for the new stack, merging, deploying the NEW empty target) may proceed without asking, using the PR flow.

## Done when
New server live and healthy, data verified complete, Thanos reads/writes through it, alerts quiet, old MinIO stopped but preserved, docs/inventory updated, evidence saved, `DONE:` sent.
