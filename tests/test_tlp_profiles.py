"""Simulate explicit GNOME requests and TLP callbacks without touching power settings."""
import logging
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "packages/infinity-config/root/usr/libexec/infinityos-tlp-profiles"


class FakeDaemon:
    def _set_property(self, *args):
        return True

    def _method_sync_profile(self, *args):
        pass


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.last = root / "last_pwr"
        self.saved = root / "profiles.conf"
        self.link = root / "tlp.d/00-infinityos-profiles.conf"
        self.link.parent.mkdir()
        self.link.symlink_to(self.saved)
        self.module = runpy.run_path(str(SCRIPT))
        self.module["current"].__globals__.update(LAST=self.last, SAVED=self.saved, DROP_IN=self.link)
        self.daemon = self.module["with_preferences"](FakeDaemon)()
        self.daemon._holds = {}
        self.daemon._logger = Mock()
        self.last.write_text("0 0")

    def select(self, name):
        value = Mock()
        value.get_string.return_value = name
        return self.daemon._set_property(None, ":1.2", "/org/freedesktop/UPower/PowerProfiles", "org.freedesktop.UPower.PowerProfiles", "ActiveProfile", value)

    def sync(self, name, source=0, automatic=True):
        self.last.write_text(f"{self.module['PROFILES'][name][0]} {source}\n")
        self.daemon._method_sync_profile(name, automatic, ":1.3")

    def test_ac_and_battery_independent(self):
        self.sync("performance")
        self.select("balanced")
        self.assertFalse(self.saved.exists())
        self.sync("balanced")
        self.assertEqual(self.saved.read_text(), "TLP_PROFILE_AC=BAL\n")
        self.sync("balanced", 1)
        self.select("power-saver")
        self.sync("power-saver", 1)
        self.sync("balanced")
        self.assertEqual(self.daemon._selected_profile, "balanced")
        self.select("performance")
        self.sync("performance")
        self.assertEqual(self.saved.read_text(), "TLP_PROFILE_AC=PRF\nTLP_PROFILE_BAT=SAV\n")

    def test_source_change_holds_and_unknown_are_not_preferences(self):
        self.select("balanced")
        self.sync("balanced", 1)
        self.sync("performance", 128)
        self.select("power-saver")
        self.sync("power-saver", 128)
        self.sync("balanced")
        self.daemon._holds = {1: "performance"}
        self.sync("performance")
        self.daemon._holds.clear()
        self.sync("balanced")
        self.assertFalse(self.saved.exists())

    def test_racing_selections_stale_or_failed_requests(self):
        self.select("power-saver")
        self.select("balanced")
        self.sync("power-saver")
        self.assertFalse(self.saved.exists())
        self.sync("balanced")
        with patch("time.monotonic", side_effect=[2, 20]):
            self.select("performance")
            self.sync("performance")
        with patch.object(FakeDaemon, "_set_property", return_value=False):
            self.assertFalse(self.select("performance"))
        self.sync("performance")
        self.assertEqual(self.saved.read_text(), "TLP_PROFILE_AC=BAL\n")

    def test_respect_custom_configuration_and_disabled_switching(self):
        self.select("balanced")
        self.sync("balanced", automatic=False)
        self.assertFalse(self.saved.exists())
        (self.link.parent / "00-custom.conf").write_text("TLP_PROFILE_AC=PRF\n")
        self.select("balanced")
        self.sync("balanced")
        self.assertFalse(self.saved.exists())
        self.sync("balanced", 1)
        self.select("power-saver")
        self.sync("power-saver", 1)
        (self.link.parent.parent / "tlp.conf").write_text("TLP_PROFILE_BAT=BAL\n")
        self.select("balanced")
        self.sync("balanced", 1)
        self.assertEqual(self.saved.read_text(), "TLP_PROFILE_BAT=SAV\n")

    def test_missing_link_and_failed_save_do_not_break_profile_changes(self):
        self.link.unlink()
        self.select("balanced")
        self.sync("balanced")
        self.assertFalse(self.saved.exists())
        self.link.symlink_to(self.saved)
        with patch("os.fsync", side_effect=OSError("full")):
            self.select("balanced")
            self.sync("balanced")
        self.daemon._logger.warning.assert_called_once()
        self.assertFalse(self.saved.exists())

    @unittest.skipUnless(Path("/usr/bin/tlp-pd").is_file(), "needs Fedora tlp-pd")
    def test_installed_fedora_daemon(self):
        # Load real TLP and exercise its original validation and hold handlers.
        mod = runpy.run_path(str(SCRIPT))["load_daemon"]()
        mod.TLP_LAST_PROFILE = str(self.last)
        mod.ProfilesDaemon._set_property.__globals__.update(LAST=self.last, SAVED=self.saved, DROP_IN=self.link)
        daemon = self.daemon = mod.ProfilesDaemon(logging.getLogger("test"), "info")
        daemon._connection = Mock()
        daemon._check_polkit_auth = Mock(return_value=True)
        with patch.object(mod.subprocess, "Popen") as process:
            self.assertTrue(self.select("balanced"))
            process.assert_called_once()
            self.sync("balanced")
            self.assertEqual(self.saved.read_text(), "TLP_PROFILE_AC=BAL\n")
            cookie = daemon._method_hold_profile("power-saver", "temporary", "test", ":1.5", mod.INTERFACE_NAME)
            self.sync("power-saver")
            daemon._method_release_profile(cookie, ":1.5")
            self.sync("balanced")
            self.assertEqual(self.saved.read_text(), "TLP_PROFILE_AC=BAL\n")
