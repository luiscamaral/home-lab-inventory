# Scan and clean up Jellyfin video files

Use the existing worker to scan suspect videos before you change the library.
The scan does not write to the NAS, move files, or delete files.

## Scan a batch

From the repository checkout, run the script in the Jellyfin worker. Store the
report in a private local file. The report contains exact NAS paths.

```bash
umask 077
ssh dockerserver-1 'docker exec -i --user jellyfin jellyfin-rffmpeg-worker python3 - /volume2/video/family --limit 100' \
  < scripts/audit-jellyfin-media.py \
  > docs/evidence/jellyfin-family-audit.log
```

Use `/volume2/video` or `/volume2/homes/andre/pineapple` as the base path. Give
one or more files or folders below those paths. Scan one folder at a time to
cover more than 100 files. The script skips hidden folders and Synology metadata
folders. It writes the probe count and any walk errors to stderr.

Each JSON line records the path and the test result. List the files that need
review:

```bash
jq -c 'select(.status != "video_packets_read")' docs/evidence/jellyfin-family-audit.log
```

| Result | Meaning |
| --- | --- |
| `external_video_reference` | The video track points to a different file. The probe did not read video packets from this file. |
| `no_video_stream` | The probe found no video track. Check whether the file is meant to contain video. |
| `no_video_packets_in_sample` | The probe did not find video packets in its sample. Check the file before you move it. |
| `probe_timeout`, `probe_error`, or `not_a_regular_file` | Inconclusive. Check the file, access, and worker health. |
| `video_packets_read` | The worker read video packets in the sample. This does not verify the entire file. |

## Review and clean up

1. Review each flagged file. Do not treat a timeout, probe error, or a small file as proof of damage.
2. For an external reference, look for the original in the old photo library or backup. Export a self-contained video.
3. Probe the replacement on the worker. Do not overwrite the only copy of a file.
4. After review and approval, move confirmed reference or unusable files to a NAS folder Jellyfin does not scan.
   Record the original paths so you can move the files back. Do not delete them.
5. Rescan the library and retry trickplay. Mark the item resolved once the replacement works or Jellyfin no longer
   scans the reference.

Before you move a queued file, check that it still matches the saved SHA-256
when the queue includes one. If the hash changed, scan it again. This avoids
moving a good replacement that took the same path.

## December 31 reference files

The workstation has a private JSON lines queue at
`docs/evidence/2026-12-31-jellyfin-cleanup-queue.log`. The queue lists nine
`cleanup_pending` MP4 reference files and their hashes. It is not tracked by
Git. These files point to an old iPhoto library and contain no readable video
packets. No files were moved or deleted when the queue was created.

At 14:31 UTC on December 31, 2026, a worker scan found all nine references.
It also read video packets from a comparison file and reported no directory errors.
