"""GTK integration checks run in the existing Fedora/Xvfb gate."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
except (ImportError, ValueError):
    Gtk = None


@unittest.skipUnless(Gtk, "GTK requires Fedora and Xvfb")
class TweaksPageTests(unittest.TestCase):
    def setUp(self):
        if not Gtk.init_check():
            self.skipTest("GTK needs a display")
        root = Path(__file__).resolve().parents[1]
        for package in ("infinity-setup", "infinity-config"):
            sys.path.insert(0, str(root / "packages" / package / "root/usr/share/infinityos"))
        import config_tweaks_page
        self.ui = config_tweaks_page
        self.owner = SimpleNamespace(status=Gtk.Label())
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        with patch.object(self.ui.threading, "Thread"):
            self.controls = self.ui.TweaksControls(self.owner, self.body)

    def test_groups_and_live_switch_states(self):
        self.controls._finished({"cec": True, "surround": False}, None)
        self.assertEqual(self.controls.states["cec"].get_text(), self.ui.tr("On"))
        self.assertEqual(self.controls.states["surround"].get_text(), self.ui.tr("Off"))
        self.assertEqual(self.body.get_first_child().get_first_child().get_text(), self.ui.tr("Hardware").upper())
        mirrors = self.controls.buttons["mirrors"].get_parent()
        self.assertEqual(mirrors.get_prev_sibling().get_first_child().get_text(), self.ui.tr("Performance").upper())

    def test_busy_and_error_states_keep_retry_available(self):
        self.assertTrue(self.controls.busy)
        self.assertTrue(all(not button.get_sensitive() for button in self.controls.buttons.values()))
        self.controls._finished({"cec": True, "surround": False}, None)
        self.assertEqual(self.controls.buttons["cec"].get_label(), self.ui.tr("Disable"))
        with patch.object(self.ui.threading, "Thread") as thread:
            self.controls.buttons["cec"].emit("clicked")
            self.assertEqual(thread.call_args.kwargs["args"], ("cec", False))
        self.assertTrue(self.controls.busy)
        self.controls._finished({"cec": True}, "Authorization cancelled")
        self.assertEqual(self.owner.status.get_text(), "Authorization cancelled")
        self.assertFalse(self.controls.busy)
        self.assertTrue(all(button.get_sensitive() for button in self.controls.buttons.values()))

    def test_nvidia_sleep_fix_is_opt_in_and_reversible(self):
        button = self.controls.buttons["nvidia"]
        row = button.get_parent()
        self.assertFalse(row.get_visible())
        self.controls._finished({}, None)
        self.assertFalse(row.get_visible())
        for enabled, label in ((False, "Enable"), (True, "Disable")):
            self.controls._finished({"nvidia": enabled}, None)
            self.assertTrue(row.get_visible())
            self.assertEqual(button.get_label(), self.ui.tr(label))
            with patch.object(self.ui.threading, "Thread") as thread:
                button.emit("clicked")
                self.assertEqual(thread.call_args.kwargs["args"], ("nvidia", not enabled))
            self.assertFalse(button.get_sensitive())
        self.controls._finished({}, None)
        self.assertFalse(row.get_visible())

    def test_legacy_sleep_setting_only_offers_removal(self):
        button = self.controls.buttons["nvidia-reset"]
        self.assertFalse(button.get_parent().get_visible())
        self.controls._finished({"nvidia-reset": True}, None)
        self.assertFalse(self.controls.buttons["nvidia"].get_parent().get_visible())
        self.assertTrue(button.get_parent().get_visible())
        self.assertEqual(button.get_label(), self.ui.tr("Remove"))
        with patch.object(self.ui.threading, "Thread") as thread:
            button.emit("clicked")
            self.assertEqual(thread.call_args.kwargs["args"], ("nvidia-reset", False))
        self.controls._finished({"nvidia": False}, None)
        self.assertFalse(button.get_parent().get_visible())

    def test_in_progress_tweak_blocks_window_close(self):
        from config import InfinityConfig
        self.owner.tweaks = self.controls
        self.assertTrue(InfinityConfig._close_requested(self.owner))

    def test_mirror_optimization_is_a_repeatable_action(self):
        self.controls._finished({}, None)
        button = self.controls.buttons["mirrors"]
        self.assertEqual(button.get_label(), self.ui.tr("Optimize"))
        with patch.object(self.ui.threading, "Thread") as thread:
            button.emit("clicked")
            self.assertEqual(thread.call_args.kwargs["args"][0], "mirrors")
        self.assertFalse(button.get_sensitive())
        self.assertEqual(self.owner.status.get_text(), self.ui.tr("Checking RPM mirrors…"))
        self.controls._finished({}, "RPM mirror optimization is enabled.")
        self.assertTrue(button.get_sensitive())
        self.assertEqual(button.get_label(), self.ui.tr("Optimize"))

    def test_boot_repair_is_repeatable_and_keeps_the_ui_responsive(self):
        if "boot" not in self.controls.buttons:
            self.skipTest("Boot repair is x64 only")
        self.controls._finished({}, None)
        button = self.controls.buttons["boot"]
        with patch.object(self.ui.threading, "Thread") as thread:
            button.emit("clicked")
            self.assertEqual(thread.call_args.kwargs["args"][0], "boot")
        self.assertFalse(button.get_sensitive())
        self.assertEqual(self.owner.status.get_text(), self.ui.tr("Looking for EFI loaders…"))
        self.controls._finished({}, "Windows")
        self.assertTrue(button.get_sensitive())
        self.assertEqual(button.get_label(), self.ui.tr("Scan and add"))


class BootRepairTests(unittest.TestCase):
    def test_repair_uses_fixed_privileged_action_and_reports_results(self):
        root = Path(__file__).resolve().parents[1]
        for package in ('infinity-setup', 'infinity-config'):
            sys.path.insert(0, str(root / 'packages' / package / 'root/usr/share/infinityos'))
        import config_tweaks
        with patch.object(config_tweaks.subprocess, 'run') as command:
            command.return_value = SimpleNamespace(returncode=0, stdout='["Windows"]')
            self.assertIn('Windows', config_tweaks.apply('boot'))
            self.assertEqual(command.call_args.args[0], ['pkexec', '/usr/libexec/infinityos-efi-entries', '--repair'])
            command.return_value.stdout = '[]'
            self.assertIn('unchanged', config_tweaks.apply('boot'))
            command.return_value.returncode = 126
            self.assertIn('approval', config_tweaks.apply('boot'))
