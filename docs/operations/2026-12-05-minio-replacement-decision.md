# Decision: replace the frozen MinIO image

- Date: 2026-12-05. Author: agent `p0-minio`.
- Status: **accepted** 2026-12-05 by the coordinator (Silo, pinned by digest).
  The maintenance window needs separate user approval.
- Evidence: [evidence/2026-12-05-minio-replacement/README.md](evidence/2026-12-05-minio-replacement/README.md).
- Source item: P0-2 in [the container audit](evidence/2026-12-05-container-version-audit/update-priority-list.md).

## Problem

Both MinIO sites run `minio/minio:latest` = `RELEASE.2025-09-07T16-13-09Z`. The upstream repo is archived.
Docker Hub and quay.io have no tags for it. The server gets no more security fixes.

## What we need

1. S3 API that Thanos uses (multipart, list, delete). Versioning is not needed.
2. Console login through Keycloak OIDC (claim `policy`).
3. Policies and service accounts, so each client has its own key.
4. Prometheus metrics.
5. Two sites (ds-1 and ds-2) that copy each other.
6. Works on NFS. NFS stays the storage (operating rules, section 7).
7. A safe way to move about 1 TB over a flaky NFS path.
8. A public image. Free, no paid tier, no trial.

## Candidates

Scores: 2 = good, 1 = partial or extra work, 0 = missing.

| Need | Silo (MinIO fork) | RustFS | SeaweedFS | Garage | Ceph RGW |
| --- | --- | --- | --- | --- | --- |
| Maintained (release in the last 30 days) | 2 (2026-11-12, 12 releases in 2026) | 2 (1.0.7, 2026-11-26) | 2 (4.56, weekly) | 2 (v2.6.0) | 2 |
| S3 for Thanos | 2 (same code as today) | 2 | 2 | 2 | 2 |
| Keycloak console login | 2 (same `MINIO_IDENTITY_OPENID_*` settings) | 2 (OIDC with PKCE) | 1 (STS, no simple console mapping) | 0 | 1 |
| Policies and service accounts | 2 (same IAM, same Terraform provider) | 1 (MinIO-like, new tooling) | 1 (own IAM model) | 1 (keys per bucket only) | 1 |
| Prometheus metrics | 2 (same `minio_*` names, dashboards and alert keep working) | 1 (new names) | 1 (new names) | 1 (new names) | 1 |
| Two-site copy | 2 (same site replication) | 1 (new, young) | 1 (filer sync) | 2 (zones) | 1 (multisite, heavy) |
| NFS storage | 2 (same as today) | 1 (untested here) | 1 (untested here) | 1 (needs local metadata DB, SQLite/LMDB on NFS is risky) | 0 |
| Move of 1 TB | **2 (none: reuses the data in place)** | 0 (full copy) | 0 (full copy) | 0 (full copy) | 0 (full copy) |
| Public image, free | 2 (`docker.io/pgsty/silo`, signed, SBOM) | 2 | 2 | 2 | 2 |
| Change to clients and IaC | 2 (one image line per stack) | 0 | 0 | 0 | 0 |
| **Total (of 20)** | **20** | 12 | 11 | 11 | 10 |

## Recommendation

**Silo (`docker.io/pgsty/silo`)**, pinned by tag and digest.

Why:

- It is the MinIO code base with fixes. It keeps the data format (`.minio.sys`, `xl-single`), `MINIO_*` settings,
  `/minio/*` paths, `minio_*` metrics, site replication, OIDC and the console.
- Our data uses `xl-single`, which Silo loads. So there is no 1 TB copy over the flaky NFS path.
- No client changes: same IPs, ports, keys, policies, Prometheus jobs, dashboards and alert.
  The Terraform provider (`aminueza/minio`) and `scripts/sync-minio-service-accounts.py` keep working.
- Licence AGPL-3.0, no CLA, no paid edition.

Risks and limits:

- A single group of maintainers (Pigsty). Mitigation: pin the digest. RustFS stays the fallback plan.
- Silo writes new IAM revision records on first start. An old MinIO binary must not start on that data again.
  Rollback therefore means "restore the backup", not "change the image back".
- Both sites must switch in one window. The Silo IAM guide does not support mixed old and new sites in one
  replication group.
- Silo does not fix the drive flapping on minio-1. That is the NAS network path, owned by another session.

## Plan for Silo

1. PR A (this record): docs only.
2. PR B: in `stacks/minio.yml` and `stacks/minio-2.yml`, set
   `image: docker.io/pgsty/silo:RELEASE.2026-11-12T00-00-00Z@sha256:c20d112390b9a9ce8c11b8af95ad35bcaa62f4759663c09c936cd8d2b511f329`.
   Remove the Watchtower label (the tag is pinned). Keep everything else. Merge. Do not apply yet.
3. Pre-pull the image on ds-1 and ds-2 (no change to running containers).
4. Approval gate: maintenance window. Steps in the window:
   1. Stop `thanos-compact` (ds-2) so no compactor writes. Thanos sidecars keep blocks on local disk and upload later.
   2. Stop both MinIO containers.
   3. Take a btrfs snapshot of the NAS share `servers` (holds `MinIO/minio-data` and `MinIO/minio-2-data`). It is
      instant and uses little space at first. This is the rollback point.
   4. Apply PR B from merged `main` with `-target` for both stacks. Both sites start on Silo.
   5. Check: version, `/minio/health/cluster`, buckets, site replication status, service-account logins
      (`sync-minio-service-accounts.py --check`), Prometheus targets, a signed read of an old Thanos block.
   6. Start `thanos-compact`. Check that sidecar uploads and `thanos-store` work.
5. Keep the snapshot for a rollback period (proposed 14 days). Delete it only after user approval.

Downtime: S3 is down from step 4.2 until both sites are healthy. The estimate is 10 to 30 minutes. The first start
on NFS may take longer. Thanos queries for recent data still work from the Prometheus sidecars. Long-range queries
fail during the window.

Rollback: stop both Silo containers. Restore both data folders from the snapshot. Apply the previous image line
(the old image `sha256:69b2ec20…` is still on both hosts). Any blocks uploaded after the snapshot are lost from the bucket.
The sidecars upload them again only if they are still on local disk.

## Alternatives if Silo is rejected

RustFS is the next choice. It has OIDC with Keycloak, site replication and an Apache-2.0 licence. It needs a full
copy of about 1 TB, new metrics names, new dashboards and new IAM tooling.

## Result and follow-ups

The switch ran on 2026-12-05 between 03:26Z and 03:34Z. S3 was down for about one minute.
Record: `evidence/2026-12-05-minio-replacement/window-log.md`.

Open items. Each one needs the user's decision before anything runs:

| Item | State | Note |
| --- | --- | --- |
| Delete the NAS snapshot `servers@GMT-07-2026.12.04-20.26.50` (`minio-pre-silo-20261205`) | **due 2026-12-19**, needs approval | Locked, read-only. It is the rollback point. The NAS frees no space from deletes in the share until it is gone |
| Lifecycle rules for old versions (`thanos`, `mbx-craftaudible`) | PR #237, draft, not applied | Frees about 590 GiB on minio-1 (743 GiB used for 147 GiB of current data). Deletes old versions for good. The snapshot holds them until it is deleted |
| thanos-compact loop on partial blocks on minio-2 | PR #242, draft runbook | Recommended: point the compactor and ruler at minio-1 |
| The two sites hold different Thanos objects | analysis in `evidence/2026-12-05-minio-replacement/replication-and-oidc.md` | All writes since October are on both sites. The difference dates from May to September |
| Legacy `dockermaster/docker/compose/minio/docker-compose.yml` still names `minio/minio:latest` | not deployed | Remove or update in a clean-up PR |
