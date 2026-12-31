"""Regression tests for the read-only Jellyfin media audit."""

import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

path = Path(__file__).resolve().parents[1] / "scripts" / "audit-jellyfin-media.py"
spec = importlib.util.spec_from_file_location("audit_jellyfin_media", path)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


class AuditTest(unittest.TestCase):
    def test_external_video_reference(self):
        data = json.dumps({"streams": [{"index": 2}]})
        stderr = "Skipped opening external track: stream 2, alias: path='/old/original.mp4'"
        self.assertEqual(mod.classify(data, stderr), ("external_video_reference", 0))

    def test_audio_reference_does_not_flag_video(self):
        data = json.dumps({"streams": [{"index": 0, "nb_read_packets": "N/A"}]})
        self.assertEqual(mod.classify(data, "Skipped opening external track: stream 1"),
                         ("no_video_packets_in_sample", 0))

    def test_reads_packets_without_claiming_whole_file_is_good(self):
        data = json.dumps({"streams": [{"index": 0, "nb_read_packets": "17"}]})
        self.assertEqual(mod.classify(data, ""), ("video_packets_read", 17))
        self.assertEqual(mod.classify('{"streams": []}', ""), ("no_video_stream", 0))

    def test_hidden_dirs_and_symlinks_are_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "video.mp4").touch()
            (root / "audio.mp3").touch()
            (root / ".hidden.mp4").touch()
            (root / "@eaDir").mkdir()
            (root / "@eaDir" / "media.mp4").touch()
            (root / "alias.mp4").symlink_to(root / "video.mp4")
            self.assertEqual(list(mod.media_paths(root, [])), [root / "video.mp4"])

    def test_timeout_is_not_bad_file_result(self):
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / "video.mp4"
            media.touch()
            with mock.patch.object(mod.subprocess, "run", side_effect=subprocess.TimeoutExpired("ffprobe", 8)):
                self.assertEqual(mod.audit(media, 8)["status"], "probe_timeout")


if __name__ == "__main__":
    unittest.main()
