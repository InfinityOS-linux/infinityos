"""Keep the renamed application and its RPM upgrade path consistent."""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packages/infinity-setup"


class SetupIdentityTests(unittest.TestCase):
    def test_desktop_files_and_application_id_match(self):
        app = (PACKAGE / "root/usr/share/infinityos/launcher.py").read_text()
        desktop = (PACKAGE / "root/usr/share/infinityos/launcher.desktop").read_text()
        autostart = (PACKAGE / "root/usr/share/infinityos/launcher-autostart.desktop").read_text()
        self.assertIn('application_id="org.infinityos.Setup"', app)
        self.assertIn('title="InfinityApps"', app)
        self.assertIn('scroller.set_overlay_scrolling(False)', app)
        self.assertIn("Name=InfinityApps\n", desktop)
        self.assertIn("Exec=infinity-setup\n", desktop)
        self.assertIn("Icon=/usr/share/icons/hicolor/512x512/apps/infinity-setup.png\n", desktop)
        self.assertIn("Exec=infinity-welcome --first-run\n", autostart)
        welcome = (PACKAGE / "root/usr/share/applications/org.infinityos.Welcome.desktop").read_text()
        self.assertIn("Exec=/usr/bin/infinity-welcome --fullscreen\n", welcome)
        self.assertTrue((PACKAGE / "root/usr/share/infinityos/launcher-icons/infinity-setup.png").is_file())
        self.assertNotIn("NEXT_START", app)
        self.assertNotIn("Run at next startup", app)
        wizard = (PACKAGE / "root/usr/share/infinityos/welcome/wizard.py").read_text()
        self.assertIn("MARKER.exists()", wizard)
        self.assertIn("MARKER.touch()", wizard)
        self.assertNotIn("MARKER.touch()", app)
        self.assertNotIn("self.applied", app)

    def test_upgrade_keeps_first_run_state_and_old_favorites(self):
        app = (PACKAGE / "root/usr/share/infinityos/launcher.py").read_text()
        spec = (PACKAGE / "infinity-setup.spec").read_text()
        builder = (ROOT / "packages/build-rpm.sh").read_text()
        alias = (PACKAGE / "legacy.desktop").read_text()
        wizard = (PACKAGE / "root/usr/share/infinityos/welcome/wizard.py").read_text()
        self.assertIn('"infinityos/launcher-complete"', wizard)
        self.assertIn('os.execv("/usr/bin/infinity-welcome"', app)
        self.assertIn("Obsoletes:      infinity-launcher < 1.0.1", spec)
        self.assertIn("Provides:       infinity-launcher", spec)
        for old_id in ("infinity-launcher.desktop", "org.infinityos.Launcher.desktop"):
            with self.subTest(old_id=old_id):
                self.assertIn(f"/usr/share/applications/{old_id}", spec)
                self.assertIn(f"/usr/share/applications/{old_id}", builder)
        self.assertIn("Name=InfinityApps\n", alias)
        self.assertIn("Exec=infinity-setup\n", alias)
        self.assertIn("NoDisplay=true\n", alias)

    def test_setup_and_terminal_rpms_do_not_claim_the_same_icons(self):
        builder = (ROOT / "packages/build-rpm.sh").read_text()
        setup_spec = (PACKAGE / "infinity-setup.spec").read_text()
        terminal_spec = (ROOT / "packages/infinity-terminal/infinity-terminal.spec").read_text()
        self.assertIn("launcher-icons/infinity-setup.png", builder)
        self.assertNotIn('launcher-icons/"infinity-*.svg', builder)
        self.assertIn("/usr/share/icons/hicolor/512x512/apps/infinity-setup.png", setup_spec)
        self.assertNotIn("/usr/share/icons/hicolor/scalable/apps/infinity-*.svg", setup_spec)
        self.assertNotIn("/usr/share/icons/hicolor/scalable/apps/infinity-*.svg", terminal_spec)
        self.assertIn("/usr/share/icons/hicolor/scalable/apps/infinity-ai.svg", terminal_spec)
        self.assertEqual(
            (PACKAGE / "root/usr/share/infinityos/launcher-icons/infinity-ai.svg").read_bytes(),
            (ROOT / "packages/infinity-terminal/root/usr/share/icons/hicolor/scalable/apps/infinity-ai.svg").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
