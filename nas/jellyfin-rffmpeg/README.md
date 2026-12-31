# Jellyfin rffmpeg worker

This folder holds the NAS side of the Jellyfin remote FFmpeg setup.

Jellyfin runs on the Synology NAS (`JellyOL`). It sends `ffmpeg` and `ffprobe` work to a Docker worker on
`dockerserver-1` (`192.168.48.45`, SSH port `2222`). The worker reads the live media files from the NAS
over NFS. No media files are copied.

## Upstream

- Project: `joshuaboniface/rffmpeg` (GPL-3.0)
- Pinned commit: `f54ac843c7c8a157562e7ce37aaebbc5cb41354e` (2025-11-03)

`rffmpeg` is the upstream script with three small local changes:

1. If a command references a NAS path outside the NFS exports the worker can see, the script uses the
   local fallback (`/var/packages/ffmpeg8/target/bin/ffmpeg`). This keeps the `Pineapple-Shows` library
   working without exporting `/volume2/homes`.
2. The control-mode check looks at the script basename, so a symlink named `ffmpeg` still works if its
   directory path contains the word `rffmpeg`.
3. The SSH child runs in its own process group. On SIGTERM or another cancel signal, the script sends
   SIGTERM to that group and also asks the worker (`rffmpeg-cancel`) to stop the exact remote `ffmpeg`
   command line, so the remote process does not continue after Jellyfin cancels a job. The process exits
   on the signal after cleanup.

## Files

- `rffmpeg`: upstream wrapper with the three local changes.
- `rffmpeg.yml`: config deployed to `/etc/rffmpeg/rffmpeg.yml`.
- `trickplay.yml`: Jellyfin `TrickplayOptions` tuning deployed to `system.xml`
  (`ProcessThreads: 8`, `ProcessPriority: Normal`).

The Docker worker image and its SSH `ForceCommand` live in
`dockerserver-1/docker/jellyfin-rffmpeg-worker/`.

## Apply and rollback

```bash
scripts/sync-nas-jellyfin-rffmpeg.py             # dry run
scripts/sync-nas-jellyfin-rffmpeg.py --apply     # install on NAS and restart Jellyfin
scripts/sync-nas-jellyfin-rffmpeg.py --revert    # restore original Jellyfin config and restart
```

The script installs a small Python 3.8 virtual environment for `click` and `PyYAML` in the
`sc-jellyfin` home directory. It installs the wrapper, deploys the SSH key from Vault
(`secret/homelab/jellyfin-rffmpeg`), initializes the `rffmpeg` database, sets `TMPDIR`, updates
`--ffmpeg` in the SynoCommunity `service-setup`, sets `TranscodingTempPath` in `encoding.xml`, and
sets Jellyfin trickplay `ProcessThreads` and `ProcessPriority` in `system.xml`.
