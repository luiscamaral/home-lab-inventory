# Jellyfin rffmpeg worker

This folder holds the NAS side of the Jellyfin remote FFmpeg setup.

Jellyfin runs on the Synology NAS (`JellyOL`). It sends `ffmpeg` and `ffprobe` work to a Docker worker on
`dockerserver-1` (`192.168.48.45`, SSH port `2222`). The worker reads the live media files from the NAS
over NFS. No media files are copied.

## Upstream

- Project: `joshuaboniface/rffmpeg` (GPL-3.0)
- Pinned commit: `f54ac843c7c8a157562e7ce37aaebbc5cb41354e` (2025-11-03)

The NAS wrapper sends jobs only to `remote.host`. If the worker is down or an input path is not shared,
Jellyfin gets an error. The wrapper never runs FFmpeg or FFprobe on the NAS. A failed SSH call does not
mark the worker unavailable for later jobs.

Each job uses its own SSH connection. The NAS wrapper terminates its SSH child when it exits on a signal.
It also asks the worker to stop the remote job. Linux parent-death signals cover abrupt process exits.
SSH keepalives help release jobs if the connection breaks. A hard NFS mount can still delay process exit
until the NAS replies.

`Pineapple-Shows` uses a read-only NFS export for dockerserver-1. The export covers only
`/volume2/homes/andre/pineapple`, not the whole home directory.

## Files

- `rffmpeg`: upstream wrapper with local changes for worker-only processing and cancellation.
- `rffmpeg.yml`: config deployed to `/etc/rffmpeg/rffmpeg.yml`.
- `trickplay.yml`: Jellyfin `TrickplayOptions` tuning deployed to `system.xml`
  (`ProcessThreads: 8`, `ProcessPriority: Normal`). It also sets `ImageExtractionTimeoutMs: 120000`
  in `system.xml`. Jellyfin waits 120 seconds for new thumbnail files before it stops an unresponsive job.

The Docker worker image and its SSH `ForceCommand` live in
`dockerserver-1/docker/jellyfin-rffmpeg-worker/`.

## Apply and rollback

Apply the NFS export, the dockerserver-1 mount, and the Portainer stack before you apply the NAS wrapper.
Check that `/nfs/pineapple` is a live NFS mount on dockerserver-1. Check that the worker can read a media
file from it before you start Jellyfin.

```bash
scripts/sync-nas-jellyfin-rffmpeg.py             # dry run
scripts/sync-nas-jellyfin-rffmpeg.py --apply     # install on NAS and restart Jellyfin
# Do not use --revert for worker-only operation. It restores NAS FFmpeg.
```

The script installs a small Python 3.8 virtual environment for `click` and `PyYAML` in the
`sc-jellyfin` home directory. It installs the wrapper, deploys the SSH key from Vault
(`secret/homelab/jellyfin-rffmpeg`), initializes the `rffmpeg` database, sets `TMPDIR`, updates
`--ffmpeg` in the SynoCommunity `service-setup`, sets `TranscodingTempPath` in `encoding.xml`, and
sets Jellyfin trickplay `ProcessThreads` and `ProcessPriority` in `system.xml`.
