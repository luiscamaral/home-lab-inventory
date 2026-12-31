#!/usr/bin/env python3
"""Audit a batch of NAS video files from inside the Jellyfin worker."""

import argparse
from collections import Counter
from collections.abc import Iterator
from itertools import islice
import json
import os
from pathlib import Path
import re
import subprocess
import sys

FFPROBE = "/usr/lib/jellyfin-ffmpeg/ffprobe"
MEDIA_ROOTS = (Path("/volume2/video"), Path("/volume2/homes/andre/pineapple"))
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".ts", ".mts", ".m2ts", ".mpg", ".mpeg", ".wmv"}
SKIP_DIRS = {"@eaDir", "#recycle", "#snapshot"}
REFERENCE = re.compile(r"Skipped opening external track: stream (\d+)\b")


def positive_integer(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def media_paths(root: Path, errors: list[OSError]) -> Iterator[Path]:
    if root.is_file():
        if root.suffix.lower() in VIDEO_SUFFIXES:
            yield root
        return
    for directory, subdirs, files in os.walk(root, onerror=errors.append):
        subdirs[:] = sorted(d for d in subdirs if not d.startswith(".") and d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(directory) / name
            if not name.startswith(".") and path.suffix.lower() in VIDEO_SUFFIXES and not path.is_symlink():
                yield path


def classify(stdout: str, stderr: str) -> tuple[str, int]:
    data = json.loads(stdout)
    streams = data.get("streams") or []
    if not streams:
        return "no_video_stream", 0
    stream = streams[0]
    raw_packets = stream.get("nb_read_packets")
    packets = int(raw_packets) if raw_packets not in (None, "N/A") else 0
    if packets:
        return "video_packets_read", packets
    if str(stream["index"]) in REFERENCE.findall(stderr):
        return "external_video_reference", 0
    return "no_video_packets_in_sample", 0


def audit(path: Path, timeout: int) -> dict:
    result = {"path": str(path), "status": "probe_error"}
    try:
        if not path.is_file():
            return result | {"status": "not_a_regular_file"}
        result["size_bytes"] = path.stat().st_size
        checked = subprocess.run(
            [FFPROBE, "-v", "trace", "-protocol_whitelist", "file", "-read_intervals", "%+#128",
             "-count_packets", "-select_streams", "V:0", "-show_entries", "stream=index,nb_read_packets",
             "-of", "json", f"file:{path}"],
            check=False, capture_output=True, text=True, errors="replace", timeout=timeout,
        )
        if checked.returncode:
            return result | {"exit_code": checked.returncode}
        status, packets = classify(checked.stdout, checked.stderr)
        return result | {"status": status, "video_packets_in_sample": packets}
    except subprocess.TimeoutExpired:
        return result | {"status": "probe_timeout"}
    except (OSError, ValueError, KeyError, TypeError):
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", metavar="NAS_PATH", nargs="+", type=Path)
    parser.add_argument("--limit", type=positive_integer, default=100, help="max files to probe; default 100")
    parser.add_argument("--timeout", type=positive_integer, default=8, help="seconds per file; default 8")
    args = parser.parse_args()
    if not Path(FFPROBE).is_file():
        parser.error("run this script inside the Jellyfin worker")
    roots = []
    for path in args.paths:
        try:
            root = path.resolve(strict=True)
        except (OSError, RuntimeError):
            parser.error(f"cannot resolve NAS path: {path}")
        if not any(root.is_relative_to(allowed) for allowed in MEDIA_ROOTS):
            parser.error(f"path is not under a supported media mount: {path}")
        roots.append(root)
    errors: list[OSError] = []
    paths = (path for root in roots for path in media_paths(root, errors))
    counts: Counter[str] = Counter()
    for path in islice(paths, args.limit):
        finding = audit(path, args.timeout)
        counts[finding["status"]] += 1
        print(json.dumps(finding), flush=True)
    scanned = sum(counts.values())
    print(json.dumps({"scanned": scanned, "statuses": counts, "directory_errors": len(errors),
                      "limit_reached": scanned == args.limit}), file=sys.stderr)
    return 0 if scanned and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
