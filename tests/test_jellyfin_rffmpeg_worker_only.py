"""Run the deployed CLI against a fake SSH transport and a real SQLite database."""

import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import yaml

SOURCE = Path(__file__).resolve().parents[1] / "nas" / "jellyfin-rffmpeg"
WORKER = "192.168.48.45"


class WorkerOnlyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config_file = self.root / "rffmpeg.yml"
        self.ssh_log = self.root / "ssh.log"
        self.local_log = self.root / "local.log"
        self.wrapper = self.root / "rffmpeg"
        shutil.copyfile(SOURCE / "rffmpeg", self.wrapper)
        for name in ("ffmpeg", "ffprobe"):
            (self.root / name).symlink_to(self.wrapper)

        fake_ssh = self.root / "ssh"
        fake_ssh.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" "$*" >> "$SSH_LOG"\n'
            'exit "${SSH_RESULT:-0}"\n'
        )
        local_ffmpeg = self.root / "local-ffmpeg"
        local_ffmpeg.write_text('#!/bin/sh\ntouch "$LOCAL_LOG"\n')
        for executable in (fake_ssh, local_ffmpeg):
            executable.chmod(0o755)
        self.env = dict(os.environ, RFFMPEG_CONFIG=str(self.config_file),
                        SSH_LOG=str(self.ssh_log), LOCAL_LOG=str(self.local_log))
        self.env.pop("RFFMPEG_POSTGRES_USER", None)
        self.config = yaml.safe_load((SOURCE / "rffmpeg.yml").read_text())
        self.config["rffmpeg"]["logging"]["log_to_file"] = False
        self.config["rffmpeg"]["directories"]["state"] = str(self.root)
        self.config["rffmpeg"]["commands"].update(
            ssh=str(fake_ssh), fallback_ffmpeg=str(local_ffmpeg),
            fallback_ffprobe=str(local_ffmpeg),
        )
        self.write_config()
        self.cli("rffmpeg", "init", "--no-root", "-y").check_returncode()
        for host in ("127.0.0.1", "192.168.48.46", WORKER):
            self.cli("rffmpeg", "add", host).check_returncode()

    def write_config(self):
        self.config_file.write_text(yaml.safe_dump(self.config))

    def cli(self, binary, *args, ssh_result=0):
        return subprocess.run(
            [sys.executable, str(self.root / binary), *args],
            env=dict(self.env, SSH_RESULT=str(ssh_result)),
            capture_output=True, text=True, timeout=10,
        )

    def test_worker_outage_never_runs_local_and_next_job_recovers(self):
        first = self.cli("ffmpeg", "-version", ssh_result=255)
        self.assertEqual(first.returncode, 255, first.stderr)
        self.assertEqual(self.cli("ffmpeg", "-version").returncode, 0)
        calls = self.ssh_log.read_text().splitlines()
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertIn(f"jellyfin@{WORKER}", call)
            self.assertIn("-o ControlMaster=no -o ControlPath=none", call)
        self.assertFalse(self.local_log.exists())

    def test_pineapple_probe_uses_worker_even_with_stale_bad_state(self):
        connection = sqlite3.connect(self.root / "rffmpeg.db")
        with connection:
            connection.execute(
                "INSERT INTO states (host_id, process_id, state) "
                "SELECT id, 999999, 'bad' FROM hosts WHERE hostname = ?", (WORKER,)
            )
        connection.close()
        result = self.cli("ffprobe", "file:/volume2/homes/andre/pineapple/Movies/Test file.mkv")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"jellyfin@{WORKER} /usr/lib/jellyfin-ffmpeg/ffprobe", self.ssh_log.read_text())

    def test_unexported_path_does_not_start_a_job(self):
        for path in ("/volume2/homes/andre/private/example.mkv",
                     "/volume2/video/../private/example.mkv"):
            with self.subTest(path=path):
                result = self.cli("ffmpeg", "-i", f"file:{path}")
                self.assertEqual(result.returncode, 1)
                self.assertIn("not exported", result.stderr)
        self.assertFalse(self.ssh_log.exists())
        self.assertFalse(self.local_log.exists())

    def test_missing_worker_does_not_select_other_database_hosts(self):
        self.cli("rffmpeg", "remove", WORKER).check_returncode()
        for args in (("ffmpeg", "-version"), ("rffmpeg", "run", "ffmpeg", "-version")):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 1)
                self.assertIn("Local execution is disabled", result.stderr)
        self.assertFalse(self.ssh_log.exists())
        self.assertFalse(self.local_log.exists())

    def test_missing_or_loopback_worker_config_fails_closed(self):
        for host in (None, "localhost", "127.0.0.2"):
            with self.subTest(host=host):
                self.config["rffmpeg"]["remote"]["host"] = host
                self.write_config()
                self.assertEqual(self.cli("ffmpeg", "-version").returncode, 1)
        self.assertFalse(self.ssh_log.exists())
        self.assertFalse(self.local_log.exists())
