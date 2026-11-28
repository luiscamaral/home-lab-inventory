# MinIO and service health check, 2026-11-28

Collected 2026-11-28 23:15 to 23:40 UTC. Read-only. I changed nothing on any host.

Sources: SSH to the three Docker hosts by IP. SSH to pfSense and the NAS (no sudo). The Prometheus, Alertmanager
and MinIO admin APIs. Vault (values never printed). Git history.
Not checked: the switch CLI, Omada, and anything on the NAS that needs root.

## Answer

MinIO and the services around it are not fixed. The drive on minio-1 still goes offline many times a day.
Thanos cannot upload blocks. Grafana does not answer. The cause is the same NAS network path as before.

## Direct observations

| Claim | Evidence |
| --- | --- |
| minio-1 took its drive offline 1,612 times from Nov 6 to Nov 28. Every probe stalled 30 s. | `03-minio-log.txt` |
| Events: 53 in the last 24 h, 95 in the last 72 h, 3 in the last hour. The last one was 23:17 UTC. | `03-minio-log.txt` |
| Both MinIO sites report one drive OK at the moment of the check. | `03-minio-mc.txt` |
| minio-2 holds 10,198 objects (285 GiB). minio-1 holds 27,530 objects (732 GiB). | `03-minio-mc.txt` |
| Full 1500-byte pings to the NAS address `192.168.2.50` lose 26 to 36 percent from all four vantage points. | `02-link-*.txt` |
| The same pings to `192.168.0.50` and `192.168.1.50` lose 0 to 1 percent. | `02-link-*.txt` |
| A 4 MiB read over NFS did not finish in 60 s from ds-1 and ds-2. The same read on the NAS takes 0.11 s. | `02-link-ds1.txt`, `02-link-ds2.txt`, `02-link-nas.txt` |
| The NAS interface `eth4` reports no errors, no CRC errors and no drops. Its MTU is now 1500. | `02-link-nas.txt` |
| The Thanos S3 account and the metrics token work on minio-1. minio-2 rejects both. | `09-svcacct.txt` |
| Prometheus cannot scrape minio-2. The error is 403 Forbidden. | `08-prom-targets.txt` |
| The NAS sidecar uploads through `s3.d.lcamaral.com`. That name balances across both MinIO sites. | `06-thanos.txt`, repo file `s3.d.lcamaral.com.conf` |
| Both Thanos sidecars log "Access Key Id does not exist" more than 600 times in 6 h. | `06-thanos.txt` |
| Alert `ThanosBucketUploadsStalled` started firing on Nov 27 at 07:59 UTC and still fires. | `04-alerts.txt` |
| Grafana does not answer. Four threads wait in uninterruptible I/O. A SQLite journal file exists. | `10-sweep.txt`, `11-grafana.txt` |
| Reads of `grafana.db` over NFS take about 1.2 s each, and one read failed. | `11-grafana.txt` |
| The public Portainer URL timed out once in three tries. The direct address works. | `12-portainer-public.txt`, `10-sweep.txt` |
| All three Docker hosts run with no soft NFS mounts. Containers are healthy except Grafana and zot-meta-backup. | `01-health-*.txt` |
| Vault has three voters. All four Portainer endpoints are up. | `10-sweep.txt` |

## What the evidence supports

The NAS network path `eth4` / `192.168.2.50` loses large frames. NFS runs over one TCP connection per host,
so large transfers crawl and small probes queue behind them. When a MinIO probe waits 30 s, MinIO takes the
drive offline. This chain fits every number above. I did not observe the queueing directly.

Another session recorded where the loss sits. Its notes say the NAS `eth4` path runs behind switch port `Te1/0/25`,
and that port shows about 10 percent input errors. Paths that avoid that port lose 0 to 0.2 percent.
See `docs/operations/evidence/2026-11-22-net-check/28-retest-2026-11-28.txt` on branch
`fix/grafana-duplicate-provisioning`. I did not verify the switch side myself.

Thanos fails for two reasons that add up.

1. The ds-1 sidecar talks to minio-1 directly. When the drive is offline, minio-1 cannot load its account list.
   It answers "IAM sub-system not initialized" or "Access Key Id does not exist".
2. The NAS sidecar goes through `s3.d`. Some of its requests land on minio-2. minio-2 has no `thanos` account,
   so it rejects them.

The repo already warns about the second point in `terraform/portainer/vault.tf`. Root-owned MinIO service
accounts do not replicate between sites. Someone must create them by hand on both.

Grafana hangs because its SQLite database sits on the same NFS path. This is the same cause, seen in another service.

## What I missed earlier

- On Nov 5 I rebuilt minio-2 from an empty data directory. I did not recreate the `thanos` and `metrics`
  service accounts on it. The warning was in the repo. I did not read it.
- On Oct 30 I saw the same "Access Key Id does not exist" error on Thanos compact. I did not trace it then.
  The account was already missing on minio-2 before my rebuild.
- On Nov 6 I wrote that Thanos recovered. That was wrong. It worked for a few hours, then failed again.

## Not established

- Why Te1/0/25 shows input errors. The cause may be a cable, a port, or the far-end switch.
- Whether replication from minio-1 to minio-2 still moves. I counted objects once. I did not measure a rate.
- Whether minio-1 can serve every Thanos block. A listing works only between drive drops.
- Why `zot-meta-backup` refuses connections on port 9199. Its health check times out.
- Whether Grafana recovers by itself when the NFS path recovers.

## Live changes that are not in the repo yet

- The `hard` NFS option in `/etc/fstab` on all three Docker hosts. No repo file records it.
- Branches `feat/storage-policy` and the earlier ops branches are not merged. Other PRs put some of their content
  on `main`: the runner pin, the ds-2 agent address and the ds-1 `daemon.json`.
- `feat/storage-policy` was written before rule 7 (NFS is fixed, never propose moving off it). Review it against
  that rule before any PR.
