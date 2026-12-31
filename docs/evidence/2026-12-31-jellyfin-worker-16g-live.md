# Jellyfin worker-only rollout with 16 GiB

## Scope and approval

Applied [PR #285](https://github.com/luiscamaral/home-lab-inventory/pull/285) and
[PR #286](https://github.com/luiscamaral/home-lab-inventory/pull/286) from clean, detached checkouts of
merged `main` (`dfdddd8` and `c58a2f4`). The user approved the live rollout and asked for a 16 GiB cap
before work began on PR #286. No new cloud resources or media copies were needed.

## Deployment, 2026-12-31 12:29 to 12:33 UTC

| Source and command | Result |
| --- | --- |
| `scripts/sync-nas-exports.py --apply` | Added only `/volume2/homes/andre/pineapple`, read-only for `192.168.48.45`. Backup: `/etc/exports.iac-backup.20261231T123019Z`. |
| `scripts/sync-nfs-mounts.py --host ds-1 --apply` | Added only `/nfs/pineapple`. Existing containers and mounts stayed up. Backup: `/etc/fstab.bak-20261231-053035`. |
| `findmnt -M /nfs/pineapple` on dockerserver-1 | NFS 4.1 from `192.168.1.50`, `ro,hard`, client address `192.168.48.45`. |
| Docker build and push on dockerserver-1 | Published `8.1.3-2-rffmpeg3` to existing Zot. Manifest: `sha256:affd1eced65c784b8e208317ad88a1db3344f09b05b40f8e58b0a95d1139c55b`. |
| Terraform saved plan and apply, target `portainer_stack.jellyfin_rffmpeg_worker` | Updated only stack 185 in place. State backup: `terraform.tfstate.backup-jellyfin-worker-20261231T123207Z`. |
| `docker inspect` and `memory.events` on dockerserver-1 | Image `rffmpeg3`, healthy, `17179869184` bytes RAM, `8000000000` NanoCPUs, `oom=0`, `oom_kill=0`. |
| Worker FFprobe and temp file test as `jellyfin` | Read a Pineapple video and wrote to the shared temp directory. Removed the test file. |
| `scripts/sync-nas-jellyfin-rffmpeg.py --apply` | Installed the worker-only wrapper and config. Initialized the database as `sc-jellyfin` and started Jellyfin. |

## Live verification, 2026-12-31 12:33 to 12:35 UTC

| Source and command | Result |
| --- | --- |
| NAS `sudo synopkg status jellyfin`, `ps`, and `/health` | Package running. Jellyfin uses `--ffmpeg /volume2/@apphome/jellyfin/bin/ffmpeg`. Health returned `Healthy` on the NAS and the workstation. |
| Jellyfin HTTP `/System/Info/Public` | Server `JellyOL`, version `12.4.0`. |
| NAS wrapper test as `sc-jellyfin` | FFprobe found a video stream. A short trickplay run produced five JPEGs. An HLS run produced a valid playlist and one segment. The NAS saw both sets of files. |
| NAS wrapper with a test config and a closed SSH port | Returned `255` with no local FFprobe output. The next probe with the normal config succeeded. The test did not change production settings. |
| NAS wrapper `SIGKILL` test and `docker top` | Waited for a tagged worker job to report progress, then killed its NAS wrapper. No tagged FFmpeg job remained on the worker. |
| NAS `ps` and rffmpeg log since startup | At 12:35:04 UTC, no NAS package FFmpeg ran. The log showed 29 worker launches and no other launches. |
| Worker `docker stats` and `memory.events` | At 12:35:05 UTC, 4.34 MiB of 16 GiB in use at idle. No OOM events after the smoke tests. |
| Sync `--check` for the NAS exports, NFS mounts, and Jellyfin wrapper | All matched merged source. |
| Terraform plan for `portainer_stack.jellyfin_rffmpeg_worker` | No changes. No other stacks were in scope. |

The unprivileged `synopkg status` returned `263` just after startup while root status showed the package
running. Use root status and HTTP health for live checks. Earlier results from the unprivileged status
command alone do not prove that Jellyfin was stopped.

Test output was removed. These checks did not include playback through a user client, the full library
trickplay run, or long-term worker load. They do not establish 99.9999% availability.
