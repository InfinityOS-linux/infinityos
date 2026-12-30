"""Check the GDM theme packer against both stock and previously styled resources."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
STYLE = ROOT / "root/usr/libexec/infinityos-style-gdm"
PREFIX = "/org/gnome/shell/theme/"
STOCK = "#lockDialogGroup { background-color: #222226; }\n"
PREVIOUS = """/* Infinity OS GDM background v2: black with a faint bottom glow. */
#lockDialogGroup {
  background-image: url("resource:///org/gnome/shell/theme/infinityos-login.svg");
}
/* Infinity OS GDM account picker v1 */
.login-dialog-user-list-item {
  border: 2px solid #7770B7;
}
.login-dialog-not-listed-button:hover .login-dialog-not-listed-label {
  color: #ffffff;
  text-decoration: underline;
}
.third-party { color: red; }
"""


@unittest.skipUnless(shutil.which("gresource") and shutil.which("glib-compile-resources"), "GLib tools required")
class GreeterTheme(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.theme = self.work / "theme.gresource"
        self.background = self.work / "background.png"
        self.background.write_bytes(b"packaged wallpaper")

    def build(self, dark, light):
        files = {"gnome-shell-dark.css": dark, "gnome-shell-light.css": light,
                 "gnome-shell-high-contrast.css": STOCK}
        for name, css in files.items():
            (self.work / name).write_text(css)
        entries = "".join(f"<file>{name}</file>" for name in files)
        (self.work / "theme.xml").write_text(
            f'<gresources><gresource prefix="{PREFIX}">{entries}</gresource></gresources>')
        subprocess.run(["glib-compile-resources", "theme.xml"], cwd=self.work, check=True)

    def extract(self, name):
        return subprocess.check_output(["gresource", "extract", self.theme, PREFIX + name])

    def test_install_upgrade_and_reapply(self):
        self.build(STOCK, STOCK + PREVIOUS)
        command = [STYLE, self.theme, self.background]
        subprocess.run(command, check=True)
        for variant in ["dark", "light"]:
            css = self.extract(f"gnome-shell-{variant}.css").decode()
            self.assertEqual(css.count("theme/login-background.png"), 1)
            self.assertEqual(css.count("Infinity OS GDM account picker v2"), 1)
            self.assertNotIn("infinityos-login.svg", css)
            self.assertNotIn("account picker v1", css)
            self.assertIn("StPasswordEntry.login-dialog-prompt-entry:focus", css)
            if variant == "light":
                self.assertIn(".third-party { color: red; }", css)
                self.assertIn("Infinity OS light authentication contrast", css)
            else:
                self.assertIn("Infinity OS Chroma authentication", css)
        self.assertEqual(self.extract("gnome-shell-high-contrast.css"), STOCK.encode())
        self.assertEqual(self.extract("login-background.png"), self.background.read_bytes())
        first = self.theme.stat()
        subprocess.run(command, check=True)
        self.assertEqual(self.theme.stat().st_ino, first.st_ino)
        self.background.write_bytes(b"updated wallpaper")
        subprocess.run(command, check=True)
        self.assertEqual(self.extract("login-background.png"), self.background.read_bytes())

    def test_incompatible_theme_is_left_intact(self):
        self.build(STOCK, ".unsupported {}")
        before = self.theme.read_bytes()
        result = subprocess.run([STYLE, self.theme, self.background], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.theme.read_bytes(), before)
