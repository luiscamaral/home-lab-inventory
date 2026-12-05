# Lifecycle rules, minio-2 ghost removal, store throttle and snapshot deletion

- Date: 2026-12-05, 06:49Z to 10:30Z. Agent: `p0-minio`.
- Approvals: the coordinator relayed the user's explicit approval for each step below.
- Data files: `ghost-removal/` (key list, block plan with the reason per block, 8,847 version records).

## 1. Lifecycle rules (PR #237 and PR #248)

| Step | Result |
| --- | --- |
| Pre-check | The plan held only `NoncurrentVersionExpiration 1d`, `ExpiredObjectDeleteMarker` and `AbortIncompleteMultipart 7d`. No rule expires current objects. Thanos reads by key without a version id, so it reads only current versions |
| 07:05Z apply #237 (minio-1) | 2 policies created. Silo dropped the multipart rule (it cleans stale uploads itself after 24 h), which left a plan diff |
| Finding | Site replication does not copy lifecycle rules (`ILM Expiry Replication: false`). minio-2 had no rule |
| 07:12Z apply #248 | Same rules on minio-2 through a second provider. Multipart rule removed. Plan: no changes |

Sizes (`mc admin info`, `mc du`):

| Site | Before (06:50Z) | After (10:24Z) |
| --- | --- | --- |
| minio-1 | 743 GiB, 63,299 versions, 21,830 delete markers. `thanos` 741 GiB in versions, 147 GiB current | 149 GiB, 13,124 versions, 249 delete markers |
| minio-2 | 297 GiB, 24,146 versions, 134 delete markers | 99 GiB, 23,223 versions, 6,068 delete markers (old versions of the ghost removal expire after 1 day) |

## 2. What the expiry exposed

Thanos-store logged `loading block failed … index: The specified key does not exist` in bursts at 07:26, 07:41 and 07:59Z.

- All 113 failing block ids and all 126 newly synced stale blocks were ghosts.
  They existed only on minio-2. minio-1 deleted them between May and September.
- Mechanism: expiry removed the old PUT and the delete marker of a ghost `meta.json` on minio-1.
  Then Silo's active-active read proxy answered a GET on minio-1 with minio-2's copy.
  Proof: GET on .17 returned 200 with `X-Amz-Replication-Status: REPLICA`, while a list on .17 returned `KeyCount 0`.
- Effect: long-range queries failed (`load chunks: … does not exist`). No needed block was lost.
  All 2,034 blocks that were current on minio-1 stayed loaded.

## 3. Ghost removal on minio-2

Coverage proof, for every key (not a sample):

| Category | Blocks | Keys |
| --- | --- | --- |
| `meta.json` on minio-2, all sources inside current minio-1 blocks, time range covered | 1,953 | |
| No `meta.json` on minio-2, block id is a source of a current minio-1 block | 349 | |
| **Total removed** | **2,302** | **5,840** |
| Not proven (kept) | 0 | |
| Kept on purpose: m2-only keys inside blocks that minio-1 also holds | | 2 (`01KRG257FBD2…/meta.json`, `01KZ6DR26GNF…/chunks/000001`) |

Run: 12 batches of 500 from 08:27Z to 09:19Z, `mcli rm --force` inside `minio-2-minio-1`.

- Batch 02 hit one replication error to minio-1 (`timeout … lock a resource, please reduce your request rate`).
  I stopped, and the coordinator chose slower pacing: 60 s between batches, and a gate on rate-limit log lines. No such line appeared again.
- 492 keys answered "Object does not exist". Each one was checked, and its latest version was already a delete marker.
  The compactor removed them as "aborted partial uploads" during the same hour (see below).
- Result: 0 of the 5,840 keys are still current on minio-2.

Side effect: thanos-compact stopped looping. It started at 08:52:34Z and did not restart again (restart count stays at 547).
It deleted 2,134 blocks with no `meta.json` as "aborted partial uploads": 2,015 on the ghost list, and 119 others.
None of the 119 had a `meta.json` on minio-1. It also finished deleting 11 minio-1 blocks that carried `deletion-mark.json`.

## 4. Store throttle (PR #250)

- Symptom: `count(up)` 2026-05-01..2026-12-05 returned 7 points with `Please reduce your request rate`.
- Cause: `mcli admin trace --errors` on minio-1 showed 9,002 `s3.MaxClients` HTTP 429 in 45 s, all from thanos-store.
  Silo answers 429 at once when its pool (`X-RateLimit-Limit: 608`, from the 2 GiB memory limit) is full. It does not queue.
  Upstream MinIO changed to this behavior in 2024-08 (commit `a5702f978e`).
- Fix: thanos-store objstore `http_config.max_conns_per_host: 256`. Applied 10:08Z and redeployed.
- Result: 0 429s. thanos-query returns 204 points from 2026-05-04 in 59 to 80 s. The coordinator also checked at 10:22Z.
- Still slow: Sep to Dec takes about 99 s. The compactor did not compact or downsample for weeks, so that range is thousands of
  small raw blocks. Grafana's Thanos datasource gives up after about 60 s. This is a follow-up (section 7).

## 5. NAS snapshot deletion

- 10:23:37Z: `synosharesnapshot attr set … lock=false`, then `delete servers GMT-07-2026.12.04-20.26.50`.
  The tool printed `err=[0x2A00]`, but the snapshot is gone from `list` and from `btrfs subvolume list`.
- Another snapshot of `servers` exists: `GMT-07-2026.12.05-03.00.25`, made by HyperBackup (`take-by=…/HyperBackup/…`, hidden, locked).
  I did not touch it.

| Time | `/volume2` free |
| --- | --- |
| 10:23:37Z (before) | 2,648,247,414,784 B (2.41 TiB, 91 % used) |
| 10:26:42Z | 2,904,635,465,728 B (2.64 TiB, 90 %) |
| 10:27:21Z | 2,996,200,529,920 B (2.72 TiB, 89 %) |

btrfs frees space in the background, so the number can still grow.
The HyperBackup snapshot keeps the blocks that changed after 10:00Z until HyperBackup rotates it.

## 6. Final health check (10:24Z)

- S3 canary `01KR8Z3NFT000EWVP1HJVSDEW4/index`: HTTP 200 on `s3.d`, .17 and .37.
- Health ready and cluster: 200 on both sites. Site replication: 9/9 buckets, 14/14 policies in sync.
- thanos-store: 2,042 blocks loaded, 0 load failures since 09:21Z.
- Alerts: none for MinIO, Thanos or the bucket. Firing alerts are older and unrelated (ix0 optic, switch24a, SmartArray, rustdesk, WiFi probe).
- minio-1 logged one scanner error: `.usage-cache.bin has incomplete body`, a cache file read over NFS. The scanner retries it.

## 7. Follow-ups (need a decision)

| Item | Note |
| --- | --- |
| Grafana long-range timeout | Option A: add `timeout: 300` to the Thanos datasource `jsonData` in `stacks/grafana.yml.tftpl`, then redeploy Grafana. Coordinator chose to wait first: the compactor is now catching up on compaction and downsampling. Retest in a few hours. Another branch (`fix/grafana-duplicate-provisioning`) touches the same file |
| minio-2 lacks 239 blocks (99 GiB) | Restore with `mcli admin replicate resync start m1 m2` (see `minio2-repair-analysis.md`) |
| Compactor plans on an incomplete view | It reads minio-2, which lacks those 239 blocks. Overlap halts are possible. Fix: the resync above, or point it at minio-1 |
| PR #242 | Closed. Its problem (loop on partial blocks) is gone |

## 8. Lesson

A check that minio-1 and minio-2 hold the same current keys must come before a lifecycle PR.
I skipped it. My own comparison that morning had already shown 5,842 ghost objects on minio-2.
The expiry itself was safe for minio-1's data. It removed the last versions of ghost keys on minio-1.
Then Silo's read proxy served the ghosts from minio-2, and long-range queries broke for about three hours.

Before any rule that deletes versions on a replicated bucket, compare both sites, and clean or resync the difference first.
