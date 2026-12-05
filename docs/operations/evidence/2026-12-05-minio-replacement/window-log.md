# MinIO to Silo window, 2026-12-05

- Agent: `p0-minio`. Approval: the coordinator relayed the user's approval of the window and of the NAS sudo use.
  The coordinator chose to go on while the `Ix0OpticFaultStorm` alert fired.
- Change: PR #229, merge commit `6200667`. Applied from a clean detached checkout of `origin/main` at `5d468a0`.
- Runbook: [../../2026-12-05-minio-silo-runbook.md](../../2026-12-05-minio-silo-runbook.md).

## Timeline (UTC)

| Time | Step | Result |
| --- | --- | --- |
| 03:17 to 03:21 | Baseline refresh | `baseline-refresh-0318.txt` |
| 03:25:58 | Gate checks | 0 drive-offline events in 15 min on both sites. 0 % loss on 20 pings of 1472 bytes to 192.168.1.50 from ds-1 and ds-2. No terraform process. Lock free |
| 03:26:22 | Lock taken, state backup | `terraform.tfstate.bak-20261205T032622Z-p0-minio` |
| 03:26:37 | `docker stop` thanos-compact (ds-2) | Exited (0) |
| 03:26:43 | `docker stop` both MinIO containers | both Exited (0). S3 down from here |
| 03:26:50 | NAS snapshot | `servers` snapshot `GMT-07-2026.12.04-20.26.50`, desc `minio-pre-silo-20261205`, lock=true, read-only |
| 03:27:04 | `terraform apply` of the saved plan (2 targets) | both containers recreated on Silo |
| about 03:27:30 | both sites log `Cluster replication initialized` | S3 back |
| 03:28 to 03:33 | Verification | see below |
| 03:34:06 | `docker start` thanos-compact | running (still loops on the old partial block) |
| 03:34:33 | Plan again: "No changes". Lock released | |

## Snapshot

Path: `/volume2/@sharesnap/servers/GMT-07-2026.12.04-20.26.50`.
It holds `dockermaster/docker/MinIO/minio-data` (format id `2389fe85-…`) and `minio-2-data` (format id `1f9c182e-…`).
DSM attribute `snap_size=2173769068544`: this is the share size, not the extra space used.
Created with `sudo synosharesnapshot create servers desc=minio-pre-silo-20261205 lock=true`.
The sudo password came from Vault. It was passed through stdin and never printed.

## Verification

| # | Check | Result | File |
| --- | --- | --- | --- |
| 1 | Image and version | both sites run `RELEASE.2026-11-12T00-00-00Z`, commit `44e848fe`, from the pinned digest | `verify-buckets.txt` |
| 2 | Same data | same mount paths, same `format.json` ids as before | `verify-buckets.txt` |
| 3 | Health | `silo healthcheck ready` ok and `/minio/health/cluster` 200 on both | `verify-buckets.txt` |
| 4 | Buckets and counts | all nine buckets equal to the 03:17 baseline. m1 34,454 objects and 743 GiB. m2 17,128 objects and 297 GiB | `verify-buckets.txt` |
| 5 | Site replication | 9/9 buckets, 4/4 users in sync. Policies show 14/14 (8/8 before), maybe because Silo also counts built-in policies | `verify-buckets.txt` |
| 6 | Service accounts | thanos and metrics `login ok` on m1 and m2 | `verify-s3.txt` |
| 7 | S3 through the proxy | HEAD bucket 200 and GET 200 on `s3.d`, .17 and .37 | `verify-s3.txt` |
| 8 | Old data intact | canary sha256 equal to the baseline on both sites | `verify-s3.txt` |
| 9 | Metrics scrape | `minio-1` and `minio-2` up on both Prometheus servers. `minio_cluster_capacity_usable_free_bytes` present | `verify-monitoring.txt` |
| 10 | Console login | `/api/v1/login` offers "Login with Keycloak" with client `minio`. A full browser login was not tested | this file |
| 11 | Thanos store and query | 2,033 blocks loaded. Store `minTime` unchanged. A query at 2026-06-01 returns data | `verify-monitoring.txt` |
| 12 | Thanos uploads | 0 warnings or errors in sidecar logs (ds-1, NAS) after the switch. Sidecars upload every 2 h (last 03:00Z). The first upload through Silo is due about 05:00Z. **Open** | this file |
| 13 | Restart once | minio-2 healthy 15 s after `docker restart`. S3 200 | `verify-restart.txt` |

## Not changed

- The old image `sha256:69b2ec20…` stays on ds-1 and ds-2. The old data stays in the snapshot. Nothing was deleted.
- thanos-compact still restarts in a loop on the partial block `01KQQ5MYYFYV55Y07W70K1QVTJ` on minio-2. This predates the window.
