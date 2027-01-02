"""Drive Design controls against the shipping schemas and an isolated settings backend."""
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gio, Gtk
except (ImportError, ValueError):
    Gtk = None


@unittest.skipUnless(Gtk, "GTK requires the Fedora test environment")
class DesignPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not Gtk.init_check():
            raise unittest.SkipTest("GTK tests need a display")
        root = Path(__file__).resolve().parents[1]
        for package in ("infinity-config", "infinity-setup"):
            sys.path.insert(0, str(root / "packages" / package / "root/usr/share/infinityos"))
        import config_design
        cls.ui = config_design
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        extensions = root / "root/usr/share/gnome-shell/extensions"
        for pattern in ("dash2dock*/schemas/*.xml", "wack-shell*/schemas/*.xml"):
            shutil.copy(next(extensions.glob(pattern)), tmp.name)
        shutil.copy(next((root/"vendor").rglob("*vertical-workspaces.gschema.xml")), tmp.name)
        config_root = root / "packages/infinity-config/root/usr"
        shutil.copy(config_root / "share/glib-2.0/schemas/org.infinityos.touchpad.gschema.xml", tmp.name)
        cls.session_environment = staticmethod(runpy.run_path(
            str(config_root / "libexec/infinityos-touchpad-environment"))["environment"])
        subprocess.run(["glib-compile-schemas", "--strict", tmp.name], check=True)
        cls.source = Gio.SettingsSchemaSource.new_from_directory(tmp.name, Gio.SettingsSchemaSource.get_default(), False)

    def setUp(self):
        self.backend = Gio.memory_settings_backend_new()
        self.page = self.ui.DesignPage(self.settings)
        self.addCleanup(self.page.close)

    def settings(self, schema):
        found = self.source.lookup(schema, True)
        return Gio.Settings.new_full(found, self.backend, None) if found else None

    def control(self, index):
        rows = [child for child in self.page.sheet if isinstance(child, Gtk.Box)]
        return rows[index].get_last_child()

    def test_scroll_preferences_are_independent_and_bidirectional(self):
        self.page.select("Pointer & scrolling")
        mouse = self.settings(self.ui.MOUSE)
        pad = self.settings(self.ui.PAD)
        mouse.set_boolean("natural-scroll", False)
        pad.set_boolean("natural-scroll", True)
        mouse_toggle, pad_toggle = self.control(1), self.control(2)
        self.assertFalse(mouse_toggle.get_active())
        self.assertTrue(pad_toggle.get_active())
        pad_toggle.set_active(False)
        mouse_toggle.set_active(True)
        self.assertTrue(mouse.get_boolean("natural-scroll"))
        self.assertFalse(pad.get_boolean("natural-scroll"))
        mouse.set_boolean("natural-scroll", False)
        self.assertFalse(mouse_toggle.get_active())

    def test_touchpad_settings_reach_the_gnome_session(self):
        self.assertNotIn("Touchpad", self.page.categories)
        self.page = self.ui.TouchpadPage(self.settings)
        self.addCleanup(self.page.close)
        self.assertEqual(self.page.category, "Touchpad")
        pad = self.settings(self.ui.PAD)
        curves = self.settings(self.ui.MACCURVES)
        def env():
            return dict(line.split("=", 1) for line in self.session_environment(curves).splitlines())
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_ACCEL"], "macos")
        buttons = self.control(0)
        buttons.get_last_child().get_prev_sibling().emit("clicked")
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_ACCEL"], "adaptive")
        self.assertEqual(pad.get_string("accel-profile"), "adaptive")
        self.control(4).set_value(0.082)
        self.control(6).set_value(19)
        self.control(7).set_value(50)
        self.control(8).set_value(810)
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_SCROLL_SCALE"], "0.082")
        self.assertEqual([env()["LIBINPUT_PALM_" + key] for key in ("FIRM", "EDGE", "MAJOR")],
                         ["19", "50", "810"])
        self.control(3).set_active(False)
        self.control(5).set_active(False)
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_SCROLL"], "stock")
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_PALM"], "stock")
        self.assertFalse(self.control(4).get_sensitive())
        self.assertFalse(self.control(6).get_sensitive())
        self.page.reset.emit("clicked")
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_SCROLL_SCALE"], "1.000")
        self.assertEqual(env()["LIBINPUT_PALM_MAJOR"], "740")
        self.page.undo.emit("clicked")
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_SCROLL"], "stock")
        self.assertEqual(env()["LIBINPUT_TOUCHPAD_SCROLL_SCALE"], "0.082")

    def test_grid_preview_external_changes_reset_and_undo(self):
        grid = self.settings(self.ui.GRID)
        key = "app-grid-icon-size"
        grid.set_int(key, 55)
        plus = self.control(0).get_last_child()
        plus.emit("clicked")
        self.assertEqual(grid.get_int(key), 56)
        self.assertEqual(plus.get_prev_sibling().get_text(), "56 px")
        self.page.undo.emit("clicked")
        self.assertEqual(grid.get_int(key), 55)
        self.control(1).get_last_child().emit("clicked")
        self.assertEqual(self.page.preview.grid_spec[0], grid.get_int("app-grid-columns"))
        self.page.reset.emit("clicked")
        self.assertIsNone(grid.get_user_value(key))
        self.page.undo.emit("clicked")
        self.assertEqual(grid.get_int(key), 55)
        grid.set_int(key, 90)
        self.assertEqual(self.control(0).get_last_child().get_prev_sibling().get_text(), "90 px")

    def test_wallpaper_pair_restores_exact_custom_values(self):
        self.page.select("Appearance")
        bg = self.settings(self.ui.BG)
        keys = ("picture-uri", "picture-uri-dark")
        bg.set_string(keys[0], "file:///some/other/wallpaper.jpg")
        bg.reset(keys[1])
        old = [bg.get_user_value(key) for key in keys]
        self.control(1).get_first_child().get_next_sibling().emit("clicked")
        self.assertEqual(tuple(bg.get_string(k) for k in keys), tuple(
            f"file:///usr/share/backgrounds/infinityos/{mode}-chroma-parallax.png"
            for mode in ("light", "dark")))
        self.page.undo.emit("clicked")
        self.assertEqual([bg.get_user_value(key) for key in keys], old)
        self.control(1).get_last_child().emit("clicked")
        self.assertEqual(tuple(bg.get_string(k) for k in keys), self.ui.WALLS["Glass"])
        self.page.undo.emit("clicked")
        self.assertEqual([bg.get_user_value(key) for key in keys], old)

    def test_dock_top_bar_and_missing_extension(self):
        self.page.select("Dock")
        self.control(2).get_last_child().emit("clicked")
        self.assertEqual(self.settings(self.ui.DOCK_SCHEMA).get_int("running-indicator-style"), 4)
        self.page.select("Top bar")
        self.control(0).get_last_child().emit("clicked")
        self.assertEqual(self.settings(self.ui.PANEL).get_int("panel-height"), 24)
        missing = self.ui.DesignPage(lambda s: None if s == self.ui.GRID else self.settings(s))
        self.addCleanup(missing.close)
        self.assertFalse(missing.reset.get_sensitive())
        missing.select("Top bar")
        self.assertIn((self.ui.PANEL, "panel-height"), missing.keys)
