# Can minio-2 be repaired from minio-1?

- Written 2026-12-05T07:15Z by agent `p0-minio`. Read-only analysis. Nothing was run.
- The user asked this question. The compactor change (PR #242) is deferred.
- Inputs: `replication-and-oidc.md`, `replication-compare.txt`, Silo source `cmd/bucket-replication.go`
  at tag `RELEASE.2026-11-12T00-00-00Z`, and `mcli admin replicate resync --help` in the Silo image.

## Status 2026-12-05T10:30Z

Step 2 (remove what minio-1 deleted) ran on 2026-12-05 with user approval. See `lifecycle-and-ghosts.md`.
The compactor loop stopped. Step 1 (resync the 239 missing blocks, 99 GiB) has not run. It needs a separate decision.

## Short answer

Yes, in two steps. Site replication resync alone is not enough.

1. **Restore what minio-2 lacks** with `mcli admin replicate resync start m1 m2`.
   This copies the 1,471 missing objects (99 GiB, 239 blocks).
2. **Remove what minio-1 deleted** with a list-driven delete on minio-2.
   This removes the 5,842 stale objects (2,302 blocks, 559 of them partial).

After both steps minio-2 shows the same blocks as minio-1, and the compactor loop is expected to stop.

## Why resync alone does not clean up

- In Silo 20261112 the resync path clears the old replication status first.
  Then it decides what to send. See the `Resync()` function and its code comment.
  So resync also sends objects that carry `REPLICA` on minio-1. That covers the 99 GiB gap.
- The stale objects on minio-2 are current versions there. On minio-1 the same keys only have an old PUT and a delete marker.
- The lifecycle rule applied on 2026-12-05 07:05Z expires those old PUTs on minio-1 after 1 day.
  Then it removes the lone delete markers. After that, minio-1 has nothing left for those keys, so resync has nothing to send.
- Result: resync cannot delete the stale blocks on minio-2. They need an explicit delete.

`mcli mirror m1/thanos m2/thanos` can also copy the missing objects. It writes them as new versions on minio-2.
Replication then copies them back to minio-1 as new versions, so 99 GiB is written twice. Resync keeps the version ids and does not.

## Method

Run every step on ds-2, inside `minio-2-minio-1`, with aliases `m1` (`http://192.168.59.17:9000`) and `m2` (`localhost:9000`).
Do not resend a write after a timeout. Read the state first.

1. Hold the compactor: `docker stop -t 60 thanos-compact-thanos-compact-1`. It must not write while minio-2 changes.
2. Start the resync from minio-1 to minio-2:
   `mcli admin replicate resync start m1 m2`. Follow it with `mcli admin replicate resync status m1 m2`.
   It can be stopped with `mcli admin replicate resync cancel m1 m2` and started again.
3. When the resync is done, list the keys again on both sites (same method as `replication-compare.txt`).
   Build the list of current keys on minio-2 that minio-1 does not have and that are older than 30 days. Today all of them date from May to August.
4. Save the list and a `mcli ls --versions` record of those keys. Then remove them on minio-2 in batches:
   `mcli rm --force m2/thanos/<key>` for each key, from the list, 500 keys per batch.
   Each removal adds a delete marker on minio-2. Replication sends it to minio-1, where the key is already deleted.
   The lifecycle rule on minio-2 (PR #248) then expires the old version after 1 day.
5. Compare the two sites again. Expected: the same current keys, except new blocks written during the work.
6. Start the compactor. Watch for 30 minutes. `RestartCount` must stay the same.

## Risk

| Risk | Level | Control |
| --- | --- | --- |
| Load on the NFS path while 99 GiB is copied | medium | Run it at night. Resync is resumable. Both sites already sit on the same NAS |
| minio-1 drive flaps during the resync | medium | Resync retries. If it stalls, check the status and start it again |
| Deleting an object that a sidecar wrote a moment ago | low | Delete only keys older than 30 days, from a saved list |
| The deletes cannot be undone after 1 day | medium | minio-1 already deleted these blocks months ago. They are not data that Thanos needs |
| New writes during the work | low | The compactor is stopped. Sidecars write new blocks, which replication copies as usual |

## Duration estimate

- Resync, 99 GiB: about 30 to 90 minutes at 20 to 60 MB/s. The NFS path is the limit. Observed: replication average 0.7 MB/s with peaks of 71 MB/s.
  If the path is as slow as on 2026-11-28, it can take several hours.
- Listing and deleting 5,842 objects: about 10 to 20 minutes.
- Checks: about 30 minutes.

## Does the compactor loop stop?

Expected yes. The compactor fails because minio-2 shows partial blocks that minio-1 deleted long ago.
After step 4 minio-2 shows the same blocks as minio-1. minio-1 has only 11 blocks without `index`, and all of them carry a `deletion-mark.json`.
The compactor skips such blocks and finishes deleting them.

Not proven: a different, unrelated fault can appear once the compactor runs again. It has not completed a run for weeks.

## Alternative

Point the compactor at minio-1 (PR #242, option C). It stops the loop at once and needs no data work.
It leaves minio-2 incomplete, so reads that `s3.d` sends to minio-2 can still miss old blocks.
