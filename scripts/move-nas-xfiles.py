#!/usr/bin/env python3
"""Plan, move, verify, or reverse the X-Files layout on the NAS."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from xml.etree import ElementTree

LIBRARIES = Path("/volume2/@appdata/jellyfin/data/root/default")
SEASON_VIDEO = re.compile(r"\bS(\d{2})E(\d{2})\b", re.IGNORECASE)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def occupied(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def inventory(root: Path) -> list[Path]:
    def fail_walk(error: OSError) -> None:
        raise error

    result = []
    for directory, subdirs, files in os.walk(root, followlinks=False, onerror=fail_walk):
        subdirs[:] = sorted(name for name in subdirs if name != "@eaDir")
        result.extend(Path(directory) / name for name in sorted(files))
    return result


def rebase(path: Path, moves: list[tuple[Path, Path]]) -> Path:
    for source, target in moves:
        try:
            relative = path.relative_to(source)
        except ValueError:
            continue
        path = target / relative
    return path


def signature(path: Path) -> list[int]:
    info = path.lstat()
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def add_seasons(source: Path, show: Path, counts: list[int], moves: list) -> list[Path]:
    episodes = []
    for season, expected in enumerate(counts, start=1):
        source_name = f"The X-Files (1993) S{season:02d}"
        target = show / f"Season {season:02d}"
        folder = source / source_name
        require(folder.is_dir() and not folder.is_symlink(), f"missing season: {folder}")
        require(not occupied(source / target.name), f"season destination exists: {target.name}")
        numbers = []
        for media in sorted(folder.glob("*.mkv")):
            match = SEASON_VIDEO.search(media.stem)
            require(match and int(match[1]) == season, f"unexpected episode name: {media.name}")
            numbers.append(int(match[2]))
            episodes.append(media)
        require(sorted(numbers) == list(range(1, expected + 1)), f"episode counts or names differ in {source_name}")
        moves.append((show / source_name, target))
        if (folder / "Feaaturettes").is_dir():
            require(not occupied(folder / "Featurettes"), f"featurette name collision in {source_name}")
            moves.append((target / "Feaaturettes", target / "Featurettes"))
    return episodes


def add_films(root: Path, source: Path, show: Path, films: dict, moves: list) -> None:
    for name, destination in films.items():
        folder = source / "Specials" / name
        movie_dir = root / destination
        require(folder.is_dir() and not occupied(movie_dir), f"film missing or destination occupied: {name}")
        require(folder.stat().st_dev == movie_dir.parent.stat().st_dev, f"film would cross devices: {name}")
        media = list(folder.glob("*.mkv"))
        require(len(media) == 1, f"expected one feature movie in {name}")
        moves.append((show / "Specials" / name, movie_dir))
        stem = media[0].stem
        for item in sorted(folder.iterdir()):
            if item.name.startswith((stem + ".", stem + "-")):
                new_name = movie_dir.name + item.name[len(stem):]
                require(not occupied(folder / new_name), f"film sidecar collision: {new_name}")
                moves.append((movie_dir / item.name, movie_dir / new_name))


def build_plan(config: dict) -> dict:
    root = Path(config["root"])
    source = root / config["source"]
    show = root / config["show"]
    archive = root / config["archive"]
    require(source.is_dir() and not source.is_symlink(), "source show is missing or is a symlink")
    require(not occupied(show) and not occupied(archive), "show destination or archive already exists")
    require(len({source.stat().st_dev, show.parent.stat().st_dev, root.stat().st_dev}) == 1,
            "show and archive must stay on the source filesystem")
    require(not archive.parent.is_symlink(), "archive parent is a symlink")
    if archive.parent.exists():
        require(archive.parent.stat().st_dev == source.stat().st_dev, "archive is on a different filesystem")
    moves = [(source, show)]
    episodes = add_seasons(source, show, config["episode_counts"], moves)
    films = config["films"]
    specials = source / "Specials"
    require({p.name for p in specials.iterdir() if p.name != "@eaDir"} == set(films),
            "unexpected entries in Specials; review before moving")
    add_films(root, source, show, films, moves)
    files = inventory(source)
    video_files = sum(path.suffix.lower() == ".mkv" for path in files)
    require(video_files == config["expected_video_files"], "video file inventory differs from the reviewed plan")
    archive_nfos = []
    for path in files:
        if path.suffix.lower() != ".nfo":
            continue
        if ElementTree.parse(path).getroot().tag == "movie":
            archive_nfos.append((rebase(path, moves), archive / "metadata" / path.relative_to(source)))
    moves.extend(archive_nfos)
    moves.append((show / "Specials", archive / "old-specials-folder"))
    episode_dirs = [episode.with_suffix(".trickplay") for episode in episodes]
    with_tiles = sum(any(p.stat().st_size > 0 for p in directory.glob("*/*.jpg"))
                     for directory in episode_dirs)
    return {
        "moves": [[str(src), str(dst)] for src, dst in moves],
        "files": [[str(rebase(path, moves)), signature(path)] for path in files],
        "counts": {
            "episodes": len(episodes), "seasons": len(config["episode_counts"]), "films": len(films),
            "movie_nfos_archived": len(archive_nfos), "files_checked": len(files),
            "episodes_with_trickplay_tiles": with_tiles, "episodes_without_trickplay_tiles": len(episodes) - with_tiles,
            "trickplay_jpegs": sum(p.suffix.lower() == ".jpg" and any(x.endswith(".trickplay") for x in p.parts)
                                   for p in files),
            "video_files": video_files,
        },
    }


def guard_live(config: dict) -> None:
    root = Path(config["root"])
    show = (root / config["show"]).resolve()
    require(os.access(LIBRARIES, os.R_OK | os.X_OK), "cannot inspect Jellyfin library roots")
    for link in LIBRARIES.glob("*/*.mblink"):
        text = link.read_text().strip()
        if text.startswith("/"):
            library = Path(text).resolve()
            require(library not in (show, *show.parents) and show not in library.parents,
                    "TV destination is already scanned; stop and review the migration window")
    ps = subprocess.check_output(["ps", "-eo", "pid,comm,args"], text=True)
    source_name = Path(config["source"]).name
    for line in ps.splitlines()[1:]:
        fields = line.split(None, 2)
        if len(fields) == 3 and fields[0] != str(os.getpid()) and fields[1] in ("ffmpeg", "ffprobe", "ssh", "python3"):
            require(source_name not in fields[2], "X-Files is in use; finish or stop that job and retry")


def rename(source: Path, target: Path) -> None:
    require(occupied(source), f"missing move source: {source}")
    require(not occupied(target), f"refusing to replace: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    source.rename(target)


def write_progress(archive: Path, count: int) -> None:
    temporary = archive / "progress.next"
    temporary.write_text(str(count))
    temporary.replace(archive / "progress")


def verify(plan: dict) -> None:
    for filename, expected in plan["files"]:
        require(signature(Path(filename)) == expected, f"file identity changed: {filename}")


def rollback(archive: Path, plan: dict) -> None:
    count = int((archive / "progress").read_text())
    while count:
        source, target = map(Path, plan["moves"][count - 1])
        if occupied(target):
            rename(target, source)
        else:
            require(occupied(source), f"cannot verify either side of move: {source}")
        count -= 1
        write_progress(archive, count)


def apply(config: dict, plan: dict) -> None:
    guard_live(config)
    archive = Path(config["root"]) / config["archive"]
    archive.mkdir(mode=0o700, parents=True)
    (archive / "journal.json").write_text(json.dumps(plan, indent=2) + "\n")
    write_progress(archive, 0)
    try:
        for index, (source, target) in enumerate(plan["moves"], start=1):
            write_progress(archive, index)
            rename(Path(source), Path(target))
        verify(plan)
    except (OSError, RuntimeError):
        rollback(archive, plan)
        raise


def run_on_nas(mode: str, config: dict) -> None:
    archive = Path(config["root"]) / config["archive"]
    if mode in ("verify", "rollback"):
        plan = json.loads((archive / "journal.json").read_text())
        if mode == "rollback":
            guard_live(config)
            rollback(archive, plan)
            print("Rollback complete. The journal remains in the archive.")
            return
        require(int((archive / "progress").read_text()) == len(plan["moves"]), "migration is not fully applied")
        verify(plan)
    else:
        guard_live(config)
        plan = build_plan(config)
        if mode == "apply":
            apply(config, plan)
    print(json.dumps({"mode": mode, "archive": str(archive), **plan["counts"]}, sort_keys=True))


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("plan", "apply", "verify", "rollback"), nargs="?", default="plan")
    cli.add_argument("--manifest-json", help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.manifest_json is not None:
        try:
            run_on_nas(args.mode, json.loads(args.manifest_json))
            return 0
        except (OSError, RuntimeError, ValueError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
    repo = Path(__file__).resolve().parents[1]
    config = (repo / "nas/jellyfin-media/xfiles-move.json").read_text()
    command = shlex.join(["/usr/bin/python3", "-", args.mode, "--manifest-json", config])
    with Path(__file__).open("rb") as script:
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "nas", command],
                              stdin=script, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
