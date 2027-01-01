"""Check the media layout move and its rollback with local test files."""

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "move-nas-xfiles.py"
spec = importlib.util.spec_from_file_location("move_nas_xfiles", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


class MoveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "shows").mkdir()
        self.config = {
            "root": str(self.root), "source": "movies/Box", "show": "shows/The X-Files (1993)",
            "archive": ".jellyfin-migrations/test", "episode_counts": [1], "expected_video_files": 3,
            "films": {"Fight the Future (1998)": "movies/The X-Files - Fight the Future (1998)"},
        }
        self.season = self.root / "movies/Box/The X-Files (1993) S01"
        self.season.mkdir(parents=True)
        self.episode = self.season / "The X-Files - S01E01 - Pilot.mkv"
        self.episode.write_bytes(b"episode")
        self.episode.with_suffix(".nfo").write_text("<movie><title>Incorrect</title></movie>")
        self.tile = self.episode.with_suffix(".trickplay") / "320 - 10x10/0.jpg"
        self.tile.parent.mkdir(parents=True)
        self.tile.write_bytes(b"tile")
        extras = self.season / "Feaaturettes"
        extras.mkdir()
        (extras / "Extra.mkv").write_bytes(b"extra")
        film = self.root / "movies/Box/Specials/Fight the Future (1998)"
        film.mkdir(parents=True)
        self.film = film / "The X-Files - S00E01.mkv"
        self.film.write_bytes(b"film")
        (film / "movie.nfo").write_text("<movie><year>1993</year></movie>")

    def test_move_and_reverse_preserve_inodes(self):
        plan = mod.build_plan(self.config)
        self.assertEqual(plan["counts"]["episodes_with_trickplay_tiles"], 1)
        self.assertEqual(plan["counts"]["movie_nfos_archived"], 2)
        self.assertEqual(plan["counts"]["video_files"], 3)
        tile_inode = self.tile.stat().st_ino
        film_inode = self.film.stat().st_ino
        with mock.patch.object(mod, "guard_live"):
            mod.apply(self.config, plan)
        mod.verify(plan)
        show = self.root / self.config["show"]
        self.assertEqual((show / "Season 01" / self.tile.relative_to(self.season)).stat().st_ino, tile_inode)
        self.assertTrue((show / "Season 01/Featurettes/Extra.mkv").is_file())
        self.assertFalse((show / "Season 01" / self.episode.with_suffix(".nfo").name).exists())
        movie = self.root / next(iter(self.config["films"].values()))
        self.assertEqual((movie / (movie.name + ".mkv")).stat().st_ino, film_inode)
        mod.rollback(self.root / self.config["archive"], plan)
        self.assertEqual(self.tile.stat().st_ino, tile_inode)
        self.assertEqual(self.film.stat().st_ino, film_inode)
        self.assertTrue(self.episode.with_suffix(".nfo").is_file())

    def test_fails_before_move_if_destination_exists(self):
        (self.root / self.config["show"]).mkdir()
        with self.assertRaisesRegex(RuntimeError, "destination or archive already exists"):
            mod.build_plan(self.config)
        self.assertTrue(self.episode.is_file())

    def test_rejects_an_already_indexed_show_destination(self):
        library = self.root / "library-config/TV Shows"
        library.mkdir(parents=True)
        (library / "shows.mblink").write_text(str(self.root / "shows"))
        with mock.patch.object(mod, "LIBRARIES", library.parent):
            with self.assertRaisesRegex(RuntimeError, "already scanned"):
                mod.guard_live(self.config)


if __name__ == "__main__":
    unittest.main()
