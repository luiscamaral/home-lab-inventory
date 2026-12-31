# Live Jellyfin trickplay watch

## First sample, 2026-12-31 12:41 UTC

The user started a test. These were read-only checks. The NAS uses MST (UTC minus seven hours).

| Source and scope | Observation |
| --- | --- |
| NAS `/health` and process list, 12:41:04 UTC | Healthy. No FFmpeg process from the NAS package. |
| NAS rffmpeg and Jellyfin logs, `awk`, from 05:35:04 MST | 13 worker launches, all for trickplay. No other host launches or HLS launches. Nine calls returned exit `183`. Jellyfin logged 12 trickplay errors, including three watchdog kills in this first sample. |
| Worker `docker inspect`, `docker stats`, `docker top`, and `memory.events`, 12:41:03 UTC | Healthy, no restarts, one active trickplay FFmpeg. About 207% CPU and 1.279 GiB of 16 GiB in use. `max=0`, `oom=0`, and `oom_kill=0`. |
| NAS Jellyfin logs, follow-up at 12:41:22 UTC | A fourth watchdog kill at 05:41:08 MST. A permission-denied exception also appeared in the checked log range. Its context needs a separate check. |

Fallback and memory exhaustion did not appear in this sample. The logs do not show why the watchdog timed out.

## Follow-up, 2026-12-31 12:43 UTC

| Source and scope | Observation |
| --- | --- |
| NAS Jellyfin and wrapper logs, 12:39:30 to 12:43:55 UTC | 17 worker launches. Nine exited with code `183`, five hit the watchdog, two finished with exit `0`, and one was active. No other execution targets. |
| First `183` sample, 12:43:25 UTC | FFprobe on the worker found the H.264 track but reported `pix_fmt=unknown`. A repeat of the trickplay filters on the worker returned `183`. FFmpeg reported `Cannot determine format of input 0:0 after EOF` and `Invalid data found when processing input`. The repeat sent no images to disk. |
| Permission exception context | The checked directory watcher error was at 05:18:15 MST, before this task. No permission-denied entry appeared in the current window. |
| NAS health and process list, 12:43:55 UTC | Healthy, with zero NAS package FFmpeg processes. |
| Worker statistics and cgroup events, 12:43:55 UTC | Healthy. One active FFmpeg, 579% CPU, and 516 MiB of 16 GiB in use. No restarts or memory kills. |

The first fast failure was reproducible on the worker. This test does not show that all nine files had the same defect. The watchdog failures are separate. The task was still processing a file at the end of the check. No client playback or full-task completion was observed. No live configuration was changed.
