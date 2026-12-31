# Jellyfin rffmpeg worker image

Image: `zot.d.lcamaral.com/homelab/jellyfin-rffmpeg-worker:8.1.3-2-rffmpeg3`

The image is based on `debian:trixie-slim` pinned by digest and installs
`jellyfin-ffmpeg8=8.1.3-2-trixie` (the same ffmpeg 8.1.3 Jellyfin 12.4.0 on the NAS uses). The
container runs only `sshd`. It starts an FFmpeg process on demand when Jellyfin connects over SSH.

## Security

- User `jellyfin` has UID `187774`, primary group `synocommunity` (GID `207066`), and supplementary
  group `shared` (GID `65538`). These match `sc-jellyfin` on the NAS so files written to shared NFS
  paths keep the right owner and group.
- SSH allows public-key login only for `jellyfin`.
- `sshd` runs `/usr/local/bin/limited-wrapper.py` as `ForceCommand`. That wrapper allows only
  `/usr/lib/jellyfin-ffmpeg/ffmpeg`, `/usr/lib/jellyfin-ffmpeg/ffprobe`, and `/usr/local/bin/rffmpeg-cancel`.
- `rffmpeg-cancel` stops one exact ffmpeg command line when Jellyfin cancels a job.
- `authorized_keys` is injected at deploy time from Vault `secret/homelab/jellyfin-rffmpeg`.

The wrapper is from `joshuaboniface/rffmpeg` commit `f54ac843c7c8a157562e7ce37aaebbc5cb41354e`
(GPL-3.0; see `LICENSE.rffmpeg`). It logs to stderr if `/dev/log` is missing. On Linux, it also asks
the kernel to stop the FFmpeg process if its SSH session process exits.

The worker has an 8 CPU limit and a 16 GiB memory limit. The worker health check verifies that SSH is
running and that the media, app data, and transcode bind mounts are NFS.

## Build and push

The file is named `Containerfile` because the repository Dockerfile workflows only
watch `Dockerfile` and `*.dockerfile`. Build it directly with Docker:

Run from a checkout of merged `main`:

```bash
tar cf - -C dockerserver-1/docker/jellyfin-rffmpeg-worker Containerfile limited-wrapper.py rffmpeg-cancel entrypoint.sh sshd_config \
  | ssh dockerserver-1 'docker build -f Containerfile -t zot.d.lcamaral.com/homelab/jellyfin-rffmpeg-worker:8.1.3-2-rffmpeg3 -'
```

Push after `docker login zot.d.lcamaral.com` with the Zot admin password from Vault:

```bash
ssh dockerserver-1 'docker push zot.d.lcamaral.com/homelab/jellyfin-rffmpeg-worker:8.1.3-2-rffmpeg3'
```
