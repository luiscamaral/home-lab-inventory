"""Unit tests for scripts/sync-nas-exports.py."""

import importlib.util
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "sync-nas-exports.py"
CONFIG_PATH = REPO_ROOT / "nas" / "nfs" / "exports.yml"

spec = importlib.util.spec_from_file_location("sync_nas_exports", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class FakeRemote:
    def __init__(self, exports_text: str, showmount_map: dict):
        self.exports_text = exports_text
        self.showmount_map = showmount_map
        self.applied = []
        self.rolled_back = False

    def read_exports(self, path: str) -> str:
        return self.exports_text

    def showmount(self) -> dict:
        return self.showmount_map

    def apply_exports(self, path: str, content: str, backup_path: str) -> None:
        self.applied.append((path, backup_path))
        self.exports_text = content
        cfg = mod.load_config_text(CONFIG_PATH.read_text())
        self.showmount_map = {e.path: {c.host for c in e.clients} for e in cfg.exports}

    def rollback_latest(self, path: str) -> str:
        self.rolled_back = True
        return f"{path}.iac-backup.20261231T000000Z"


class TestSyncNasExports(unittest.TestCase):
    def test_repo_config_loads_and_validates(self):
        cfg = mod.load_config_text(CONFIG_PATH.read_text())
        self.assertEqual(cfg.target_path, "/etc/exports")
        paths = [e.path for e in cfg.exports]
        self.assertIn("/volume2/video", paths)
        self.assertIn("/volume2/video/cameras", paths)
        self.assertIn("/volume2/servers", paths)

        video = next(e for e in cfg.exports if e.path == "/volume2/video")
        clients = {c.host: c.options for c in video.clients}
        self.assertIn("192.168.48.44/30", clients)
        self.assertTrue(clients["192.168.48.44/30"].startswith("ro,"))
        self.assertIn("anonuid=187774", clients["192.168.48.44/30"])
        self.assertIn("anongid=65538", clients["192.168.48.44/30"])

        appdata = next(e for e in cfg.exports if e.path == "/volume2/@appdata/jellyfin")
        appdata_clients = {c.host: c.options for c in appdata.clients}
        self.assertIn("192.168.48.44/30", appdata_clients)
        self.assertTrue(appdata_clients["192.168.48.44/30"].startswith("ro,"))
        self.assertIn("anonuid=187774", appdata_clients["192.168.48.44/30"])
        self.assertIn("anongid=207066", appdata_clients["192.168.48.44/30"])

    def test_mini_parse_matches_yaml_load(self):
        text = CONFIG_PATH.read_text()
        parsed_mini = mod.validate(mod.mini_parse(text))
        parsed_full = mod.load_config_text(text)
        self.assertEqual(parsed_mini, parsed_full)

    def test_rejects_bad_cidr_and_duplicates(self):
        bad_cidr = """
target_path: /etc/exports
exports:
  - path: /volume2/video
    clients:
      - host: 999.999.1.1/24
        options: ro,sec=sys
"""
        with self.assertRaises(mod.ConfigError):
            mod.load_config_text(bad_cidr)

        dup_path = """
target_path: /etc/exports
exports:
  - path: /volume2/video
    clients:
      - host: 192.168.0.1/26
        options: ro,sec=sys
  - path: /volume2/video
    clients:
      - host: 192.168.48.44/30
        options: ro,sec=sys
"""
        with self.assertRaises(mod.ConfigError):
            mod.load_config_text(dup_path)

    def test_parse_showmount(self):
        sample = (
            "Export list for 127.0.0.1:\n"
            "/volume2/video          192.168.0.1/26,192.168.48.44/30\n"
            "/volume2/servers        192.168.48.0/20,192.168.48.42/24\n"
        )
        parsed = mod.parse_showmount(sample)
        self.assertEqual(parsed["/volume2/video"], {"192.168.0.1/26", "192.168.48.44/30"})
        self.assertEqual(parsed["/volume2/servers"], {"192.168.48.0/20", "192.168.48.42/24"})

    def test_dry_run_check_and_apply(self):
        cfg = mod.load_config_text(CONFIG_PATH.read_text())
        rendered = mod.render_exports(cfg)
        fake = FakeRemote(exports_text="/volume2/video\t192.168.0.1/26(rw)\n", showmount_map={})

        self.assertEqual(mod.main(["--check"], remote=fake), 1)
        self.assertEqual(fake.applied, [])

        self.assertEqual(mod.main(["--apply"], remote=fake), 0)
        self.assertEqual(len(fake.applied), 1)
        self.assertEqual(fake.exports_text, rendered)

        self.assertEqual(mod.main(["--check"], remote=fake), 0)


if __name__ == "__main__":
    unittest.main()
