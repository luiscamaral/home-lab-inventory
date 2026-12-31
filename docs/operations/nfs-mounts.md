# NFS mounts from the NAS

Status: active from 2026-11-29. Owner of the change: the user. Tool: `scripts/sync-nfs-mounts.py`.

## Rule

Mount the NAS only through `192.168.1.50` (`bond0.10`, three 1 GbE links in a LAG).
Never mount `192.168.2.50` (`eth4.10`, 2.5 GbE).

## Why

Full-size pings (1472 bytes, do not fragment) to `192.168.2.50` lose 26 to 36 percent. The same pings to
`192.168.0.50` and `192.168.1.50` lose 0 to 1 percent. This held from all four vantage points on 2026-11-28:
dockermaster, both other Docker hosts, and pfSense. Another session placed the loss behind switch port `Te1/0/25`.
That port shows about 10 percent input errors. See
`docs/network/evidence/2026-11-28-minio-health-recheck/` and the `2026-11-22-net-check` evidence folder.

## What this change does not fix

Docker host traffic to the NAS crosses pfSense. It uses the `ix0` trunk twice. That trunk has its own fault
(remote faults, 700 to 1,000 per second under load). So the new address removes one proven fault. It does not
remove every cause of NFS stalls.

A fair test on ds-2 on 2026-11-29 used a container with its own network namespace. Through `192.168.1.50`,
round 1 was clean (4 KB reads in 1 ms, 32 MiB at 82 MB/s). Rounds 2 and 3 stalled. Through `192.168.2.50`,
no round was clean. Treat the change as a step, and measure it (see below).

## The trap: one NAS, one session

A Linux NFS 4.1 client treats two addresses of the same NAS as one server. If an old mount exists, a new
mount to the other address reuses the old connection. `/proc/mounts` then shows the old `addr=`. No
connection to the new address exists.

Two rules follow:

1. Unmount every NFS mount of the NAS before you mount the new address. The tool does this.
2. A probe that mounts the new address next to an old mount tests the old address. To test one address, use a
   container with its own network namespace, for example `docker run --privileged --network docker-servers-net`.

## Apply

The mounts live in `hosts/<host>/etc/nfs-mounts.fstab`. The tool replaces the NFS lines of `/etc/fstab`
for the same mount points. It leaves other lines alone.

```bash
scripts/sync-nfs-mounts.py                      # dry run. Read-only
scripts/sync-nfs-mounts.py --check              # exit 1 if a host differs
scripts/sync-nfs-mounts.py --host ds-2 --apply  # one host at a time
```

Order: ds-2, then ds-1, then dockermaster. Start with ds-2, which has the least critical services.
After each host, wait and measure before you do the next one.

The tool, for one host:

1. Pings the new address with full-size frames. It stops if the loss is above 10 percent.
2. Backs up `/etc/fstab` and installs the new lines.
3. Stops every container that uses an NFS path.
4. Unmounts every NFS mount of the NAS, then mounts from the new `fstab`.
5. Checks the live state. Each mount shows the new `addr=`. A connection to the new address exists.
   No connection to the old address exists.
6. Starts the containers and runs the Vault unseal script. It waits for health.
   Then it checks that no container still sees the old address.

If step 4 or 5 fails, the tool restores the old `fstab`, remounts and restarts the containers.

If the source only adds new mountpoints and all existing managed mounts are already healthy on the
target NAS address, the tool takes a fast path. It installs `fstab`, creates the new mount directories,
and mounts only the new paths. Running containers are not stopped, because no existing mount is moved.

Cost per host: every container that uses NFS stops for a few minutes. On a host with a Vault node, Vault
seals on restart. The tool runs `vault-auto-unseal.sh`. Check `vault operator raft list-peers` afterward.

## Measure

Before and after each host, compare:

- Kernel NFS messages: `journalctl -k --since -10min | grep -c 'nfs: server'`. The dry run prints this count.
- MinIO drive drops on ds-1: count `taking drive /data offline` lines in the `minio-minio-1` log.
- Reads: `dd if=<file on /nfs> of=/dev/null bs=1M count=32 iflag=direct`. Use a known file.
  Never run `find` over the `thanos` bucket directory. It holds hundreds of thousands of entries.

Baseline on 2026-11-29 (10 minutes): dockermaster 73, ds-1 0, ds-2 80 messages.

## Known failure: the unmount is busy

On 2026-11-29 the first apply on ds-1 stopped every container that binds a `/nfs` path. Then the unmount failed.
cadvisor and node-exporter bind the whole host filesystem with `rslave`. Each carries a copy of the NFS mounts.
Linux refuses to unmount a mount while a propagated copy is busy.

The tool now stops every container whose mount namespace holds an NFS mount. It reads `/proc/<pid>/mountinfo`.
When an unmount fails, the tool logs the error and the `fuser` output.

## Known failure: a container that will not stop

On 2026-11-29 the first apply on ds-2 stopped at `nomad_qdrant`. The NFS mount was stalling. The container had
in-flight NFS I/O, so `docker stop` failed with `tried to kill container, but did not receive an exit event`.

Its process then ended, but its containerd shim kept running. Docker listed the container as running.
Docker had no way to stop, restart or start it. The tool rolled back. The rollback also failed to start the container.

How to recognize it:

- `docker top <name>` shows no process, and the state is `running`.
- `/sys/fs/cgroup/system.slice/docker-<id>.scope/cgroup.procs` is empty.
- `docker start` says `mkdir /run/containerd/...: file exists`.

The tool now detects this, repairs it and retries. The repair is safe only when the container has no process left.
By hand, on the host:

```bash
ID=$(docker inspect -f '{{.Id}}' <name>)
cat /sys/fs/cgroup/system.slice/docker-$ID.scope/cgroup.procs        # must print nothing
ps -eo pid,cmd | grep containerd-shim-runc-v2 | grep "${ID:0:20}"   # the stale shim
sudo kill -9 <shim pid>                                              # Docker then shows the container as exited
sudo rm -rf /run/containerd/io.containerd.runtime.v2.task/moby/$ID /run/docker/runtime-runc/moby/$ID
docker start <name>
```

ds-2 logs NFS stall messages in every minute at the moment, about 7 per minute.
So there is no calm window to wait for.
If the stall continues, a stop will hang again.
A database that loads slowly from NFS, such as qdrant, needs several minutes to be ready.

## Rollback

The tool does this by itself when the mount step fails. By hand, on the host:

```bash
sudo cp -p /etc/fstab.bak-<timestamp> /etc/fstab
# stop the containers that use /nfs, then:
sudo umount /nfs/dockermaster /nfs/calibre
sudo mount /nfs/dockermaster && sudo mount /nfs/calibre
# start the containers, then unseal Vault with /usr/local/bin/vault-auto-unseal.sh
```

## Not covered yet

- Proxmox: see the Proxmox section below.
- The Docker volume `synology-search_nas-mount` sets `addr=192.168.2.50`. No container uses it, and its stack is
  not in this repo.
- The name `tnas` still resolves to `192.168.2.50` in `/etc/hosts` on the Docker hosts and on the Mac.
  Mount by address, as the source file does.

## Proxmox

The Proxmox node mounts the NAS in three places: the storages `pve-backups` and `pve-servers-shared`, and `/mnt/backups`.
The source is `hosts/proxmox-nfs-storage.json`. Apply it with `scripts/sync-proxmox-nfs-storage.py --apply`.
It refuses to run while a `vzdump` or a restore runs. No guest has a disk on these storages.
