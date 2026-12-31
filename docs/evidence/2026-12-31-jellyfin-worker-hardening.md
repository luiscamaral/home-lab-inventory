# Jellyfin worker hardening

## Before the change, 2026-12-31 12:07 UTC

These checks did not change the NAS or worker. They do not identify who stopped Jellyfin or why.

| Source and command | Result |
| --- | --- |
| NAS, `synopkg status jellyfin` | Stopped at 12:07:37 UTC. |
| NAS, `ps -eo comm,args` | No FFmpeg process from `/var/packages/ffmpeg8` in the sample. |
| Worker, `nproc` and `free -m` | 10 CPUs, 24,031 MiB RAM, and 17,077 MiB RAM available at 12:07:33 UTC. |
| Worker, `docker inspect` and `docker stats --no-stream` | `rffmpeg2` healthy, 8 CPU and 2 GiB caps, 8.4 MiB in use, no restarts. |
| Worker, `docker inspect` and cgroup `memory.events` | `OOMKilled=true`, `oom=1410`, and `oom_kill=5` on the existing container. |
| Worker, `ip route get 192.168.1.50` | The route to the NAS uses source `192.168.48.45`. |
| Worker, `findmnt` and NAS export list via `showmount -e 192.168.1.50` | Video and Jellyfin data mounts exist. The Pineapple path is not in the returned export list. |

The cgroup counters show that some worker processes ran out of memory. They do not identify which jobs the kernel killed or explain every timeout.

The unprivileged NAS account could not read `/etc/exports`. These checks did not cover playback, the full trickplay task, or the new NFS mount.

An earlier session command ran `synopkg stop` and `synopkg start` around 11:23 UTC. It reported Jellyfin running afterward. That command does not explain the stopped status at 12:07 UTC. `synopkg status jellyfin` still reported stopped at 12:18 UTC.

## Preflight, 2026-12-31 12:11 to 12:22 UTC

| Check | Result |
| --- | --- |
| `scripts/sync-nfs-mounts.py --host ds-1` | The only fstab change adds `/nfs/pineapple`. The four existing NFS mounts were live. |
| `terraform plan -target=portainer_stack.jellyfin_rffmpeg_worker` | One update in place, no adds or deletes. This plan did not check other stacks. |
| `terraform fmt -check`, `terraform validate`, and rendered `docker compose config --quiet` | Valid. The rendered worker has five mounts, eight CPUs, and an 8 GiB memory cap. |
| `python -m unittest discover -s tests -p '*jellyfin*.py'` | 13 tests passed. Tests cover worker outage, recovery, stale state, and paths outside the exports. |
| `python -m unittest discover -s tests -p test_sync_nas_exports.py` | Five tests passed with test fixtures. No live export write. |
| Local Colima build from the worker `Containerfile` | Built the amd64 image. SSH returned Jellyfin FFprobe 8.1.3. A one-second synthetic FFmpeg job succeeded. |
| Local Colima cancellation test with a new SSH connection | Observed a running 120-second FFmpeg job. It stopped within one second of `SIGKILL` on its SSH client. |
| Local Linux test of the NAS wrapper | `SIGKILL` on the wrapper stopped both its SSH process and the worker FFmpeg job. The wrapper returned `255` when the test worker port was closed. FFprobe worked again on the next call to the correct port. |

No live rollout took place during these checks. The NAS export and wrapper still need live dry runs. The local container did not use NAS media or NFS.

## Live rollout gates

Check the export diff before writing it. It must add only the Pineapple media directory for dockerserver-1. Check that the new NFS mount is live before replacing the worker. Then check media access via the worker as the Jellyfin user.

Keep Jellyfin stopped if the worker cannot pass these checks. Do not use `sync-nas-jellyfin-rffmpeg.py --revert`, since it restores NAS processing. If a rollback is needed, revert the worker or NFS changes through a follow-up PR and keep the worker-only wrapper.

After start, check FFprobe, HLS playback, and trickplay through Jellyfin. Exercise an outage through a separate test client so it cannot disrupt other users. Check for NAS FFmpeg processes, worker memory kills, and orphan jobs. One worker and one NAS do not provide an uptime guarantee.
