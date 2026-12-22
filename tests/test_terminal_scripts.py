"""Regression tests for local script activation without a second terminal."""
import configparser
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
USR = ROOT / "packages/infinity-terminal/root/usr"
HELPER = USR / "libexec/infinityos/terminal-tab"
DESKTOP = USR / "share/applications/com.infinityos.GhosTTY.Script.desktop"
tab = runpy.run_path(str(HELPER))


class ScriptTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name) / "folder with spaces"
        self.folder.mkdir()

    def run_file(self, path, keys="\n"):
        return subprocess.run([HELPER, "--run-script", path], input=keys, text=True,
                              capture_output=True, timeout=5)

    def test_handler_defaults_are_specific_to_scripts(self):
        entries = configparser.ConfigParser(interpolation=None)
        entries.read([DESKTOP, ROOT / "root/usr/share/infinityos/mimeapps.list"])
        app = entries["Desktop Entry"]
        self.assertEqual(app["Exec"], "/usr/libexec/infinityos/terminal-tab --open-script %f")
        self.assertEqual(app["Terminal"], "false")
        types = set(app["MimeType"].rstrip(";").split(";"))
        self.assertTrue({"text/x-shellscript", "text/x-python3", "application/x-ruby"} <= types)
        self.assertFalse(types & {"text/plain", "application/x-executable", "application/octet-stream"})
        for mime in types:
            self.assertEqual(entries["Default Applications"][mime], DESKTOP.name)

    def test_shebang_cwd_literal_filename_and_exit_status(self):
        script = self.folder / "a 'quote' $(touch unsafe) &.sh"
        script.write_text("#!/usr/bin/env python3\nimport os,sys\nprint(os.getcwd(), sys.argv[0])\nsys.exit(7)\n")
        script.chmod(0o755)
        args = tab["tab_arguments"](["--open-script", str(script)])
        self.assertEqual(args[0], f"--working-directory={self.folder}")
        self.assertEqual(args[2:], ["-e", str(HELPER), "--run-script", str(script)])
        result = self.run_file(script)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertIn(f"{self.folder} {script}", result.stdout)
        self.assertIn("Press Enter", result.stdout)
        self.assertFalse((self.folder / "unsafe").exists())

    def test_new_shell_script_requires_consent_without_chmod(self):
        script = self.folder / "new.sh"
        script.write_text("echo hello >> result\n")
        script.chmod(0o644)
        marker = self.folder / "result"
        self.assertEqual(self.run_file(script).returncode, 0)
        self.assertFalse(marker.exists())
        self.assertEqual(self.run_file(script, "y\n\n").returncode, 0)
        self.assertEqual(marker.read_text(), "hello\n")
        self.assertEqual(script.stat().st_mode & 0o777, 0o644)

    def test_binary_and_directory_are_rejected(self):
        script = self.folder / "bad.sh"
        script.write_bytes(b"echo bad\n\0")
        for path in (script, self.folder):
            with self.assertRaises(ValueError):
                tab["script_command"](path, True)

    def test_command_keeps_argv(self):
        argv = ["-e", "sh", "-c", 'echo "$1"', "test", "two words", "--title=x"]
        self.assertEqual(tab["tab_arguments"](argv)[1:], argv)

    def test_cold_start_waits_for_window_then_dispatches_once(self):
        try:
            from gi.repository import Gio, GLib
        except ImportError:
            self.skipTest("PyGObject is needed for the D-Bus test")
        argv = ["-e", "/usr/bin/printf", "%s", "a 'quote' & $x"]
        with patch.object(Gio, "bus_get_sync") as get_bus, patch("subprocess.run") as show:
            call = get_bus.return_value.call_sync
            call.side_effect = [
                GLib.Variant("(s)", ("<node/>",)),
                GLib.Variant("(s)", ('<node><node name="1"/></node>',)),
                GLib.Variant("()", ()),
            ]
            tab["open_tab"](argv)
            self.assertIn("show-request", show.call_args.args[0])
            self.assertEqual(call.call_count, 3)
            request = call.call_args.args
            self.assertEqual(request[2:4], ("org.gtk.Actions", "Activate"))
            self.assertEqual(request[4].unpack(), ("new-window-command", [argv], {}))


if __name__ == "__main__":
    unittest.main()
