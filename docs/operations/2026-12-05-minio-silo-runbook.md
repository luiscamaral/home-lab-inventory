# Runbook: switch both MinIO sites to Silo

- Date: 2026-12-05. Author: agent `p0-minio`.
- Decision: [2026-12-05-minio-replacement-decision.md](2026-12-05-minio-replacement-decision.md).
- Change: PR #229 (image pin on `minio` and `minio-2`).
- Baseline: `evidence/2026-12-05-minio-replacement/baseline-*.txt`.
- Approval: the window needs the user's explicit approval. Step 3 also needs the user's consent to use the NAS sudo
  password from Vault. Nothing in this runbook runs before that.

## Names used below

| Item | Value |
| --- | --- |
| Snapshot name | `minio-pre-silo-20261205` |
| Share | `servers` on NAS `/volume2` (btrfs) |
| Data folders | `/volume2/servers/dockermaster/docker/MinIO/minio-data` (m1), `.../minio-2-data` (m2) |
| Old image | `minio/minio:latest` = `sha256:69b2ec208575b69597784255eec6fa6a2985ee9e1a47f4411a51f7f5fdd193a9` (on ds-1 and ds-2) |
| New image | `docker.io/pgsty/silo:RELEASE.2026-11-12T00-00-00Z@sha256:c20d112390b9a9ce8c11b8af95ad35bcaa62f4759663c09c936cd8d2b511f329` (pulled on ds-1 and ds-2) |
| Containers | `minio-minio-1` (ds-1, .17), `minio-2-minio-1` (ds-2, .37), `thanos-compact-thanos-compact-1` (ds-2) |
| Canary block | `thanos/01KR8Z3NFT000EWVP1HJVSDEW4` (`index` sha256 `35e8c79f…dfd22`, same on both sites) |
| S3 check | `evidence/2026-12-05-minio-replacement/s3check.sh <object>` |
| State file | `<repo root>/terraform/portainer/terraform.tfstate` |

## 1. Before the window

1. PR #229 is merged with all checks green.
2. Apply checkout: `git fetch && git worktree add --detach .worktrees/apply-minio-silo origin/main`, then
   `terraform init` in `terraform/portainer` of that checkout.
3. Plan from that checkout with both `-target`s. It must show only the two `portainer_stack` updates
   (image line, Watchtower label, and the known minio-2 volume state lag). If anything else shows, stop.
4. The network is calm. No `Ix0OpticFaultStorm` and no `Switch24aTenGigPortFlapped` fires in the last 30 minutes.
   Both fired at 02:57Z today. A flap during the first Silo start makes the NFS drive go offline.
5. `pgrep -fl terraform` shows nothing, and `/tmp/inventory-portainer-apply.lock` does not exist.
6. Both hosts have NTP in sync (`timedatectl show -p NTPSynchronized --value` is `yes`).
7. `scripts/sync-minio-service-accounts.py --check` passes on m1 and m2.
8. Tell the coordinator that the window starts.

## 2. Window commands

Take the apply lock first and keep it until step 2.9 ends:

```bash
mkdir /tmp/inventory-portainer-apply.lock && echo p0-minio > /tmp/inventory-portainer-apply.lock/owner
cp <repo root>/terraform/portainer/terraform.tfstate <repo root>/terraform/portainer/terraform.tfstate.bak-$(date -u +%Y%m%dT%H%M%SZ)
```

2.1 Hold the compactor. Only one compactor may write to the bucket. Stopping it is enough, because no other compactor runs.

```bash
ssh dockerserver-2 'docker stop -t 60 thanos-compact-thanos-compact-1'
```

2.2 Stop both MinIO sites. Both must be down together. Mixed MinIO and Silo sites are not supported.

```bash
ssh dockerserver-1 'docker stop -t 120 minio-minio-1'
ssh dockerserver-2 'docker stop -t 120 minio-2-minio-1'
ssh dockerserver-1 'docker ps -a --filter name=minio-minio-1 --format "{{.Names}} {{.Status}}"'
ssh dockerserver-2 'docker ps -a --filter name=minio-2-minio-1 --format "{{.Names}} {{.Status}}"'
```

Both must show `Exited`. Thanos sidecars keep new blocks on local disk and upload them later.

2.3 Snapshot the share on the NAS. Use the DSM tool first, so the snapshot shows in DSM:

```bash
ssh nas   # then, as root via sudo with the password read from Vault secret/homelab/nas-sudo-password:
sudo /usr/syno/sbin/synosharesnapshot          # print usage; confirm the create syntax first
sudo /usr/syno/sbin/synosharesnapshot snapshot create servers desc="minio-pre-silo-20261205" lock=true
sudo ls /volume2/@sharesnap/servers/           # note the GMT name of the new snapshot
```

If the DSM tool syntax differs, use plain btrfs instead (read-only snapshot, same effect):

```bash
sudo btrfs subvolume snapshot -r /volume2/servers /volume2/@minio-pre-silo-20261205
sudo ls /volume2/@minio-pre-silo-20261205/dockermaster/docker/MinIO/
```

Check: the snapshot holds both `minio-data/.minio.sys/format.json` and `minio-2-data/.minio.sys/format.json`.
Record the snapshot path in the evidence. Do not go on without a snapshot.

2.4 Apply from the clean `main` checkout, both targets in one run:

```bash
cd .worktrees/apply-minio-silo/terraform/portainer
terraform apply -state=<repo root>/terraform/portainer/terraform.tfstate \
  -target=portainer_stack.minio -target=portainer_stack.minio_2
```

2.5 Watch both sites start. The first start may take minutes on NFS.

```bash
# Wait for "IAM load(startup) finished" and "Cluster replication initialized" on both.
ssh dockerserver-1 'docker logs -f --since 5m minio-minio-1'
ssh dockerserver-2 'docker logs -f --since 5m minio-2-minio-1'
```

## 3. Verification list

Every check is compared with the baseline files.

| # | Check | Command | Pass |
| --- | --- | --- | --- |
| 1 | Image and version | `docker inspect <ctr> --format '{{.Image}}'`, `docker exec <ctr> silo --version` | digest `c20d1123…`, `RELEASE.2026-11-12T00-00-00Z`, on both |
| 2 | Same data mounted | `docker inspect <ctr> --format '{{range .Mounts}}{{.Source}}{{end}}'` and `format.json` id | m1 id `2389fe85-…`, same paths as before |
| 3 | Health | `curl -sf http://<ip>:9000/minio/health/cluster` and `docker exec <ctr> silo healthcheck ready` | 200 / exit 0 on both |
| 4 | Buckets and counts | `mc du l/<bucket>` for the nine buckets, `mc admin info l` | same as `baseline-buckets.txt` (small drift in `thanos` is normal) |
| 5 | Site replication | `mc admin replicate status l` on both | 9/9 buckets, 8/8 policies, 4/4 users in sync, link online |
| 6 | Service accounts | `scripts/sync-minio-service-accounts.py --check` | thanos and metrics `login ok` on m1 and m2 |
| 7 | S3 through the proxy | `s3check.sh 01KR8Z3NFT000EWVP1HJVSDEW4/index` | HEAD bucket 200 and GET 200 on `s3.d`, .17 and .37 |
| 8 | Old data intact | sha256 of the canary `meta.json` and `index` on both sites | equals the baseline hashes |
| 9 | Metrics scrape | Prometheus 59.19 and 4.237, `job=minio` targets | `minio-1` and `minio-2` up |
| 10 | Console login | open `https://minio.cf.lcamaral.com`, "Login with Keycloak" | login works, buckets visible |
| 11 | Thanos store | `thanos_bucket_store_blocks_loaded` on 59.21:10902, and query 59.26 `/api/v1/stores` | about 2,030 blocks, store `minTime` still `1777780800000` |
| 12 | Thanos uploads | sidecar logs on ds-1, ds-2 and NAS show `upload new block` and no `Access Key Id` errors | new uploads within 2 h |
| 13 | Restart once | `docker restart <ctr>` on one site, then checks 3 and 7 again | still pass |

Then start the compactor and release the lock:

```bash
ssh dockerserver-2 'docker start thanos-compact-thanos-compact-1'
rmdir /tmp/inventory-portainer-apply.lock 2>/dev/null || rm -r /tmp/inventory-portainer-apply.lock
```

The compactor was already in a restart loop before the window (see "Known issues"). The window does not have to fix it.

Last, run the plan again from the apply checkout. It must show no changes for the two targets. Post the evidence on PR #229.

## 4. Rollback

If a check in section 3 fails and a restart does not help, roll back. Hold the apply lock for the whole rollback.

1. Stop the compactor and both Silo containers (commands from 2.1 and 2.2).
2. On the NAS (sudo), move the changed data aside and restore from the snapshot.
   A reflink copy on btrfs is fast and does not double the space:

   ```bash
   cd /volume2/servers/dockermaster/docker/MinIO
   sudo mv minio-data minio-data.silo-failed-$(date -u +%Y%m%dT%H%M%SZ)
   sudo mv minio-2-data minio-2-data.silo-failed-$(date -u +%Y%m%dT%H%M%SZ)
   SNAP=<snapshot path from 2.3>/dockermaster/docker/MinIO
   sudo cp -a --reflink=always "$SNAP/minio-data" minio-data
   sudo cp -a --reflink=always "$SNAP/minio-2-data" minio-2-data
   ```

3. Open a revert PR of #229, wait for green checks, merge, and apply both targets from clean `main`.
   The old image is still on both hosts, so no pull is needed.
4. Run checks 2 to 9 against the baseline. Start the compactor. Release the lock.
5. Blocks that sidecars uploaded after the snapshot are lost from the bucket. Sidecars upload them again only while
   they still have them on local disk.

Never start the old MinIO image on data that Silo has already used. Silo writes new IAM records on first start.

## 5. After the window

- Keep the snapshot for 14 days. After a rollback, also keep the `*.silo-failed-*` folders for 14 days.
  Delete them only with user approval.
- Update `inventory/docker-containers.md` (image of `minio` and `minio-2`).
- Send `DONE:` to the coordinator.

## Known issues found during the baseline (not fixed here)

- **thanos-compact restart loop.** Compact reads minio-2. There, block `01KQQ5MYYFYV55Y07W70K1QVTJ` (2026-05-03) has
  only `meta.json`, no `index` and no `chunks`. Each run fails with `open index file … no such file or directory`,
  and Docker restarts the container about every 30 s (17,628 restarts at 03:03Z). minio-1 does not have this block.
- **The sites differ.** In `thanos`, m1 has 6,807 objects (147 GiB). m2 has 11,184 objects (98 GiB).
  m1 lists 7,633 top-level prefixes. m2 lists 4,376. Site replication reports "in sync" for metadata only.
- **Old versions use most of m1's space.** m1 uses 743 GiB for 34,445 objects.
  It holds 63,281 versions and 21,830 delete markers.
  The bucket is versioned because site replication needs it. Thanos deletes leave old versions behind.
  A lifecycle rule for old versions can free space. That is a separate decision.
