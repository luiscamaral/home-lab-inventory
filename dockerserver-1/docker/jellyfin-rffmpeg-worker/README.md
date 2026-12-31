# Jellyfin rffmpeg worker image

Image: `zot.d.lcamaral.com/homelab/jellyfin-rffmpeg-worker:12.4.20261026-211555-rffmpeg1`

The image is based on `jellyfin/jellyfin:12.4.20261026-211555` so the worker has the same
`/usr/lib/jellyfin-ffmpeg/ffmpeg` and `ffprobe` as Jellyfin 12.4.0 on the NAS. The container runs only
`sshd`. It starts an FFmpeg process on demand when Jellyfin connects over SSH.

## Security

- User `jellyfin` has UID `187774`, primary group `synocommunity` (GID `207066`), and supplementary
  group `shared` (GID `65538`). These match `sc-jellyfin` on the NAS so files written to shared NFS
  paths keep the right owner and group.
- SSH allows public-key login only for `jellyfin`.
- `sshd` runs `/usr/local/bin/limited-wrapper.py` as `ForceCommand`. That wrapper allows only
  `/usr/lib/jellyfin-ffmpeg/ffmpeg` and `/usr/lib/jellyfin-ffmpeg/ffprobe`.
- `authorized_keys` is injected at deploy time from Vault `secret/homelab/jellyfin-rffmpeg`.

The wrapper is from `joshuaboniface/rffmpeg` commit `f54ac843c7c8a157562e7ce37aaebbc5cb41354e`
(GPL-3.0; see `LICENSE.rffmpeg`). One local change lets it log to stderr when `/dev/log` does not exist.

## Build and push

The file is named `Containerfile` because the repository Dockerfile workflows only
watch `Dockerfile` and `*.dockerfile`. Build it directly with Docker:

Run from a checkout of merged `main`:

```bash
tar cf - -C dockerserver-1/docker/jellyfin-rffmpeg-worker Containerfile limited-wrapper.py entrypoint.sh sshd_config \
  | ssh dockerserver-1 'docker build -f Containerfile -t zot.d.lcamaral.com/homelab/jellyfin-rffmpeg-worker:12.4.20261026-211555-rffmpeg1 -'
```

Push after `docker login zot.d.lcamaral.com` with the Zot admin password from Vault:

```bash
ssh dockerserver-1 'docker push zot.d.lcamaral.com/homelab/jellyfin-rffmpeg-worker:12.4.20261026-211555-rffmpeg1'
```
