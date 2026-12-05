# Runbook: thanos-compact loops on a partial block on minio-2

- Date: 2026-12-05. Author: agent `p0-minio`. Status: **draft, not approved**. The user decides before anything runs.
- Evidence: `docs/operations/evidence/2026-12-05-minio-replacement/replication-and-oidc.md` and `replication-compare.txt`.

## Problem

`thanos-compact` on ds-2 restarts about every 30 s (17,663 restarts by 2026-12-05T03:21Z).
It reads the bucket through minio-2 (`objstore-ds2.yml.tftpl`, endpoint `192.168.59.37`).

On minio-2, block `01KQQ5MYYFYV55Y07W70K1QVTJ` (2026-05-03) has only `meta.json`. Its `index` and `chunks` are gone.
Each run plans that block, fails with `open index file … no such file or directory`, and exits.

On minio-1 the same block was fully deleted on 2026-05-12. All four files have a delete marker there.
So the block is a leftover on minio-2, not lost data.

**The same problem exists 559 times.** minio-2 holds 559 blocks with `meta.json` but no `index`.
It also holds 2,302 blocks that minio-1 deleted long ago.
Removing one block only moves the loop to the next one.
minio-1 has 11 blocks without `index`, and each of them has a `deletion-mark.json`.
The compactor skips those and finishes their deletion.

## Options

| Option | What | Effect | Risk |
| --- | --- | --- | --- |
| A | Back up and remove the one block on minio-2 | The loop moves to the next partial block | Low. Fixes nothing on its own |
| B | Mark the one block `no-compact` | Same as A. The mark also replicates to minio-1, for a block that is not there | Low. Leaves a stray file |
| **C (recommended)** | Point the compactor and ruler at minio-1 (`objstore-ds2` endpoint `192.168.59.17:9000`) | The compactor sees the correct, complete bucket. thanos-store and sidecar-1 already use it | Low. One line of IaC. Both sites keep their data on the same NAS, so the I/O path is no worse |
| D | Remove the 2,302 stale blocks on minio-2 | Cleans minio-2 | Large delete. Needs its own plan and approval |

C fixes the loop. D is a separate clean-up, after C.

## Option A or B: one block, with a backup first

All commands run on ds-2. Never resend a write after a timeout. Read the state first.

1. Hold the compactor: `docker stop -t 60 thanos-compact-thanos-compact-1`.
2. Back up the block from minio-2 (all versions are listed first, so the record is complete):

   ```bash
   B=01KQQ5MYYFYV55Y07W70K1QVTJ
   docker exec minio-2-minio-1 sh -c 'mc alias set l http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null
     mc ls --versions -r l/thanos/'$B'/ > /tmp/'$B'.versions.txt
     mkdir -p /tmp/'$B' && mc cp -r l/thanos/'$B'/ /tmp/'$B'/
     mc alias rm l >/dev/null'
   mkdir -p /nfs/dockermaster/docker/MinIO/backups/thanos-partial-blocks
   docker cp minio-2-minio-1:/tmp/$B /nfs/dockermaster/docker/MinIO/backups/thanos-partial-blocks/
   docker cp minio-2-minio-1:/tmp/$B.versions.txt /nfs/dockermaster/docker/MinIO/backups/thanos-partial-blocks/
   ls -la /nfs/dockermaster/docker/MinIO/backups/thanos-partial-blocks/$B
   ```

   The bucket is versioned, so the old version also stays in the bucket after step 3.
   The NAS snapshot `servers@GMT-07-2026.12.04-20.26.50` holds it too.
3. Option A, remove: `mc rm -r --force l/thanos/$B/` on minio-2 (inside the container, same alias pattern).
   This adds a delete marker. Replication sends it to minio-1, where the block is already deleted.
   Option B, mark instead: run
   `thanos tools bucket mark --id=$B --marker=no-compact-mark.json --details="partial on minio-2"`.
   Use the ds-2 objstore config and a one-off `quay.io/thanos/thanos:v0.41.0` container.
4. Start the compactor: `docker start thanos-compact-thanos-compact-1`. Watch the log for 5 minutes.
   Expected: the loop moves to the next partial block.

Rollback for A: remove the delete marker (`mc rm --version-id <marker id> l/thanos/$B/meta.json`), or copy the backup back.
Rollback for B: remove `$B/no-compact-mark.json`.

## Option C: point the compactor at minio-1 (recommended)

1. PR: in `terraform/portainer/stacks/objstore-ds2.yml.tftpl` set `endpoint: 192.168.59.17:9000` and fix the header comment.
2. After merge, apply from clean `main` with the apply lock:
   `-target=portainer_stack.thanos_compact -target=portainer_stack.thanos_rule`.
3. Check: the compactor stays up for 30 minutes (`RestartCount` does not grow).
   Its log shows `compaction iterations done`
   or normal progress. `ThanosCompactHalted` does not fire. thanos-rule stays up.
4. Rollback: revert the PR and apply the same two targets.

Only one compactor may write to the bucket. This option does not add a compactor.
It moves the existing one to the other site.
