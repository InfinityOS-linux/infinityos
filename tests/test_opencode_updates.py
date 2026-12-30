"""Exercise the per-user updater without contacting npm or changing installed tools."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/infinity-setup/root/usr/share/infinityos"))
import launcher_backend
import launcher_opencode as updater


def install(prefix, release, managed=False):
    package = prefix / updater.PACKAGE
    binary = package / updater.BINARY
    binary.parent.mkdir(parents=True)
    binary.write_text(release)
    (package / "package.json").write_text(json.dumps({"name": "opencode-ai", "version": release}))
    if managed:
        (package / updater.MARKER).touch()
    link = prefix / "bin/opencode"
    link.parent.mkdir(parents=True)
    link.symlink_to("../lib/node_modules/opencode-ai/bin/opencode.exe")


class OpenCodeUpdateTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.prefix = self.home / ".local"
        self.package = self.prefix / updater.PACKAGE
        self.profile = self.home / ".config/infinityos"
        self.profile.mkdir(parents=True)
        self.output = self.enterContext(patch.object(subprocess, "check_output"))
        self.run = self.enterContext(patch.object(subprocess, "run"))

    def test_new_install_tracks_compatible_releases_and_records_ownership(self):
        def setup(command):
            self.assertEqual(command, ["npm", "install", "--global", "--prefix", str(self.prefix),
                                       "opencode-ai@^1.19.5"])
            install(self.prefix, "1.19.6")

        with patch.object(launcher_backend, "ollama_binary", return_value="/usr/bin/ollama"), \
             patch.object(launcher_backend.shutil, "which", side_effect=lambda name: name == "npm"), \
             patch.object(launcher_backend, "_run", side_effect=setup):
            launcher_backend.ensure_local_runtime(self.home, start_service=False)
        self.assertTrue((self.package / updater.MARKER).is_file())

    def test_legacy_install_stages_highest_compatible_version_before_exchange(self):
        install(self.prefix, "1.19.5")
        (self.profile / "local-ai-manual").write_text("selected")
        versions = ["2.0.0", "1.20.0-beta.1", "1.19.10", "1.19.9"]
        self.output.side_effect = [json.dumps(versions), "1.19.10\n"]

        def run(command, **kwargs):
            if "install" in command:
                self.assertEqual(command[-1], "opencode-ai@1.19.10")
                install(Path(command[command.index("--prefix") + 1]), "1.19.10")
                return
            self.assertEqual(command[:4], ["/usr/bin/mv", "--exchange", "--no-copy", "-T"])
            self.assertEqual(command[-1], self.package)
            self.assertTrue((command[-2] / updater.MARKER).is_file())
            self.assertEqual(updater.installed(self.prefix), "1.19.5")

        self.run.side_effect = run
        updater.update(self.home)
        self.assertEqual(self.run.call_count, 2)
        self.assertEqual((self.profile / "local-ai-manual").read_text(), "selected")

    def test_unmanaged_or_redirected_binary_never_contacts_registry(self):
        install(self.prefix, "1.19.5")
        updater.update(self.home)
        (self.profile / "local-ai-model").write_text("selected")
        link = self.prefix / "bin/opencode"
        link.unlink()
        link.symlink_to("/usr/bin/true")
        updater.update(self.home)
        self.output.assert_not_called()
        self.run.assert_not_called()

    def test_no_downgrades_previews_or_major_upgrades(self):
        install(self.prefix, "1.20.1", managed=True)
        for response in ("1.20.1", "1.19.9", "2.0.0", "1.21.0-rc.2", None, []):
            self.output.return_value = json.dumps(response)
            updater.update(self.home)
        self.run.assert_not_called()

    def test_failed_install_or_bad_binary_preserves_previous_version(self):
        install(self.prefix, "1.19.6", managed=True)
        self.output.return_value = '"1.20.0"'
        self.run.side_effect = subprocess.TimeoutExpired("npm", 600)
        with self.assertRaises(subprocess.TimeoutExpired):
            updater.update(self.home)
        self.run.side_effect = lambda command, **kwargs: install(kwargs["cwd"], "1.20.0")
        self.output.side_effect = ['"1.20.0"', "1.19.6\n"]
        with self.assertRaises(RuntimeError):
            updater.update(self.home)
        self.assertEqual(updater.installed(self.prefix), "1.19.6")
        self.assertEqual(list(self.package.parent.iterdir()), [self.package])
