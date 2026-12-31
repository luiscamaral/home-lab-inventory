"""Unit tests for scripts/sync-nas-jellyfin-rffmpeg.py."""

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "sync-nas-jellyfin-rffmpeg.py"

spec = importlib.util.spec_from_file_location("sync_nas_jellyfin_rffmpeg", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class TestRender(unittest.TestCase):
    def test_render_rffmpeg_script_sets_venv_shebang(self):
        out = mod.render_rffmpeg_script("#!/usr/bin/env python3\nprint('hi')\n")
        self.assertTrue(out.startswith(f"#!{mod.VENV_PYTHON}\n"))
        self.assertIn("print('hi')", out)

    def test_render_service_setup_sets_tmpdir_and_ffmpeg(self):
        original = (
            "### Generic variables and functions\n"
            "TMPDIR=${SYNOPKG_PKGTMP}\n"
            "export TMPDIR=${TMPDIR}\n"
            "--ffmpeg /var/packages/ffmpeg8/target/bin/ffmpeg\"\n"
        )
        out = mod.render_service_setup(original)
        self.assertIn(f"TMPDIR={mod.TMP_DIR}\n", out)
        self.assertIn(f"--ffmpeg {mod.FFMPEG_LINK}", out)
        self.assertIn(mod.MARKER, out)
        # Idempotent
        self.assertEqual(mod.render_service_setup(out), out)

    def test_render_encoding_xml_adds_and_replaces(self):
        original = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<EncodingOptions>\n"
            "  <EncodingThreadCount>-1</EncodingThreadCount>\n"
            "</EncodingOptions>\n"
        )
        out = mod.render_encoding_xml(original)
        self.assertIn(
            f"<TranscodingTempPath>{mod.TRANSCODE_DIR}</TranscodingTempPath>", out
        )
        # Idempotent
        self.assertEqual(mod.render_encoding_xml(out), out)

    def test_load_trickplay_config(self):
        self.assertEqual(
            mod.load_trickplay_config(
                "process_threads: 8\nprocess_priority: Normal\nimage_extraction_timeout_ms: 120000\n"
            ),
            (8, "Normal", 120000),
        )
        with self.assertRaises(mod.ConfigError):
            mod.load_trickplay_config("process_threads: 0\nprocess_priority: Normal\n")
        with self.assertRaises(mod.ConfigError):
            mod.load_trickplay_config("process_threads: 4\nprocess_priority: Urgent\n")
        with self.assertRaises(mod.ConfigError):
            mod.load_trickplay_config(
                "process_threads: 8\nprocess_priority: Normal\nimage_extraction_timeout_ms: -1\n"
            )

    def test_render_system_xml_updates_trickplay_options(self):
        original = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<ServerConfiguration>\n"
            "  <ImageExtractionTimeoutMs>0</ImageExtractionTimeoutMs>\n"
            "  <TrickplayOptions>\n"
            "    <ProcessPriority>BelowNormal</ProcessPriority>\n"
            "    <ProcessThreads>1</ProcessThreads>\n"
            "  </TrickplayOptions>\n"
            "</ServerConfiguration>\n"
        )
        out = mod.render_system_xml(original, 8, "Normal", 120000)
        self.assertIn("<ProcessPriority>Normal</ProcessPriority>", out)
        self.assertIn("<ProcessThreads>8</ProcessThreads>", out)
        self.assertEqual(ElementTree.fromstring(out).findtext("ImageExtractionTimeoutMs"), "120000")
        self.assertEqual(out, mod.render_system_xml(out, 8, "Normal", 120000))
        rollback = mod.render_system_xml(out, 8, "Normal", 0)
        self.assertEqual(ElementTree.fromstring(rollback).findtext("ImageExtractionTimeoutMs"), "0")

    def test_render_system_xml_rejects_missing_timeout(self):
        xml = "<ServerConfiguration><ProcessThreads>8</ProcessThreads>" \
              "<ProcessPriority>Normal</ProcessPriority></ServerConfiguration>"
        with self.assertRaises(mod.ConfigError):
            mod.render_system_xml(xml, 8, "Normal", 120000)

    def test_validate_private_key(self):
        begin = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        end = "-----END " + "OPENSSH PRIVATE KEY-----"
        good = f"{begin}\nabc\n{end}"
        self.assertTrue(mod.validate_private_key(good).endswith("\n"))
        with self.assertRaises(mod.ConfigError):
            mod.validate_private_key("not a key")


class FakeRemote:
    def __init__(self, files, venv_ok=True, db_ok=True):
        self.files = dict(files)
        self.venv_ok = venv_ok
        self.db_ok = db_ok

    def read_file(self, path):
        return self.files.get(path)

    def check_venv(self):
        return self.venv_ok

    def check_rffmpeg_db(self):
        return self.db_ok

    def exists(self, path):
        return path in self.files


class TestComputePlan(unittest.TestCase):
    def setUp(self):
        begin = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        end = "-----END " + "OPENSSH PRIVATE KEY-----"
        self.key = f"{begin}\nabc\n{end}\n"
        self.patch = mock.patch.object(mod, "get_private_key", return_value=self.key)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_all_items_when_files_missing(self):
        service = (
            "### Generic variables and functions\n"
            "TMPDIR=${SYNOPKG_PKGTMP}\n"
            "export TMPDIR=${TMPDIR}\n"
            "--ffmpeg /var/packages/ffmpeg8/target/bin/ffmpeg\"\n"
        )
        encoding = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<EncodingOptions>\n"
            "  <EncodingThreadCount>-1</EncodingThreadCount>\n"
            "</EncodingOptions>\n"
        )
        system = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<ServerConfiguration>\n"
            "  <ImageExtractionTimeoutMs>0</ImageExtractionTimeoutMs>\n"
            "  <TrickplayOptions>\n"
            "    <ProcessPriority>BelowNormal</ProcessPriority>\n"
            "    <ProcessThreads>1</ProcessThreads>\n"
            "  </TrickplayOptions>\n"
            "</ServerConfiguration>\n"
        )
        fake = FakeRemote(
            files={mod.SERVICE_SETUP: service, mod.ENCODING_XML: encoding, mod.SYSTEM_XML: system},
            venv_ok=False,
            db_ok=False,
        )
        plan, _ = mod.compute_plan(fake)
        joined = "\n".join(plan.items)
        self.assertIn("create Python venv", joined)
        self.assertIn("update", joined)
        self.assertIn("Trickplay ProcessThreads=8", joined)
        self.assertIn("rffmpeg database", joined)

    def test_no_changes_when_everything_matches(self):
        service_desired = mod.render_service_setup(
            "### Generic variables and functions\n"
            "TMPDIR=${SYNOPKG_PKGTMP}\n"
            "export TMPDIR=${TMPDIR}\n"
            "--ffmpeg /var/packages/ffmpeg8/target/bin/ffmpeg\"\n"
        )
        encoding_desired = mod.render_encoding_xml(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<EncodingOptions>\n"
            "  <EncodingThreadCount>-1</EncodingThreadCount>\n"
            "</EncodingOptions>\n"
        )
        rffmpeg_desired = mod.render_rffmpeg_script(
            mod.RFFMPEG_SRC.read_text()
        )
        system_desired = mod.render_system_xml(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<ServerConfiguration>\n"
            "  <ImageExtractionTimeoutMs>0</ImageExtractionTimeoutMs>\n"
            "  <TrickplayOptions>\n"
            "    <ProcessPriority>BelowNormal</ProcessPriority>\n"
            "    <ProcessThreads>1</ProcessThreads>\n"
            "  </TrickplayOptions>\n"
            "</ServerConfiguration>\n",
            8,
            "Normal",
            120000,
        )
        fake = FakeRemote(
            files={
                mod.SERVICE_SETUP: service_desired,
                mod.ENCODING_XML: encoding_desired,
                mod.SYSTEM_XML: system_desired,
                mod.RFFMPEG_BIN: rffmpeg_desired,
                mod.CONFIG_REMOTE: mod.CONFIG_SRC.read_text(),
                mod.KEY_PATH: self.key,
            },
            venv_ok=True,
            db_ok=True,
        )
        plan, _ = mod.compute_plan(fake)
        self.assertEqual(plan.items, [])


class TestSystemOnly(unittest.TestCase):
    def test_updates_config_and_restarts_without_reinstalling_wrapper(self):
        remote = mock.Mock(spec=mod.Remote)
        remote.read_file.side_effect = ["before", "after"]
        plan = mod.Plan(["update system.xml"])
        state = {"live_system": "before", "system_xml": "after"}
        self.assertEqual(mod.apply_plan(remote, plan, state), 0)
        self.assertEqual(remote.synopkg.call_args_list, [mock.call("stop"), mock.call("start")])
        remote.copy_backup.assert_called_once_with(mod.SYSTEM_XML, mock.ANY)
        remote.replace_in_place.assert_called_once_with(mod.SYSTEM_XML, "after")
        remote.install.assert_not_called()
        remote.run_sudo_checked.assert_not_called()

    def test_failed_write_restores_backup_before_restarting(self):
        remote = mock.Mock(spec=mod.Remote)
        remote.read_file.side_effect = ["before", "before"]
        remote.replace_in_place.side_effect = SystemExit("write failed")
        with self.assertRaisesRegex(SystemExit, "write failed"):
            mod.apply_system_only(remote, {"live_system": "before", "system_xml": "after"})
        remote.run_sudo_checked.assert_called_once_with(mock.ANY, "restoring system.xml")
        self.assertEqual(remote.synopkg.call_args_list, [mock.call("stop"), mock.call("start")])

    def test_refuses_unrelated_drift(self):
        remote = mock.Mock(spec=mod.Remote)
        plan = mod.Plan(["update system.xml", "install wrapper"])
        with mock.patch.object(mod, "compute_plan", return_value=(plan, {})):
            with self.assertRaisesRegex(SystemExit, "outside system.xml"):
                mod.cmd_apply(remote, system_only=True)
        remote.synopkg.assert_not_called()


if __name__ == "__main__":
    unittest.main()
