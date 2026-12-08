"""Exercise the phone integration without changing the host firewall or GNOME session."""
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/infinity-setup/root/usr/share/infinityos"))
import launcher_backend as backend
import launcher_phone as phone


class PhoneConnectTests(unittest.TestCase):
    def test_partial_install_can_retry_and_preserves_extension_preferences(self):
        app = next(item for item in backend.APPS if item.kind == "gsconnect")
        self.assertEqual((app.category, app.group, app.name), ("System", "Device tools", "Connect your phone"))
        values = {"enabled-extensions": ["other"], "disabled-extensions": ["another", phone.UUID, phone.PANEL_UUID]}
        settings = Mock()
        settings.get_boolean.return_value = False
        settings.get_strv.side_effect = lambda key: list(values[key])
        settings.set_strv.side_effect = lambda key, value: values.update({key: value}) is None
        with tempfile.TemporaryDirectory() as directory, patch.object(phone, "shell_settings", return_value=settings):
            home = Path(directory)
            rpms = {app.source}
            self.assertFalse(backend.installed(app, home, rpm_names=rpms))
            with patch.object(backend, "_run", side_effect=[None, RuntimeError("firewall")]):
                with self.assertRaisesRegex(RuntimeError, "firewall"):
                    backend.install(app, home)
            self.assertFalse(backend.installed(app, home, rpm_names=rpms))
            with patch.object(backend, "_run") as run:
                backend.install(app, home)
                run.assert_any_call(["pkexec", "dnf", "-y", "install", app.source])
                run.assert_any_call(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
                                     "--object-path", "/org/freedesktop/DBus", "--method",
                                     "org.freedesktop.DBus.StartServiceByName", phone.APP_ID, "0"])
                run.assert_any_call(["gsettings", "set", phone.APP_ID, "show-indicators", "true"])
                self.assertTrue(backend.installed(app, home, rpm_names=rpms))
                self.assertEqual(values["enabled-extensions"], ["other", phone.PANEL_UUID, phone.UUID])
                self.assertEqual(values["disabled-extensions"], ["another"])
                phone.remove(home, run)
                self.assertFalse(backend.installed(app, home, rpm_names=rpms))
                self.assertEqual(values["enabled-extensions"], ["other", phone.PANEL_UUID])

    def test_owned_firewall_rules_survive_retry_and_leave_existing_rules(self):
        existing = {(True, "home"), (False, "home")}
        rules = set(existing)
        def run(args, **kwargs):
            if args[0] == "systemctl":
                return subprocess.CompletedProcess(args, 0)
            zone = next(arg.split("=")[1] for arg in args if arg.startswith("--zone="))
            key = ("--permanent" in args, zone)
            action = args[-1].split("=")[0]
            if action == "--query-service":
                return subprocess.CompletedProcess(args, 0 if key in rules else 1)
            if action == "--add-service":
                rules.add(key)
            else:
                self.assertEqual(action, "--remove-service")
                rules.remove(key)
            return subprocess.CompletedProcess(args, 0)
        with tempfile.TemporaryDirectory() as directory, patch.object(phone.shutil, "which", return_value=True), \
             patch.object(phone, "lan_zones", return_value=["home", "work"]), \
             patch.object(phone.subprocess, "run", side_effect=run):
            state = Path(directory) / "rules.json"
            phone.firewall(True, state)
            phone.firewall(True, state)
            self.assertEqual(rules, existing | {(True, "work"), (False, "work")})
            phone.firewall(False, state)
            self.assertEqual(rules, existing)
            self.assertFalse(state.exists())

    def test_firewall_only_uses_lan_connections(self):
        with patch.object(phone, "output", side_effect=["wireguard:tun0\n802-11-wireless:wlp1s0\nloopback:lo", "home"]) as output:
            self.assertEqual(phone.lan_zones(), ["home"])
            self.assertEqual(output.call_args.args, ("firewall-cmd", "--get-zone-of-interface=wlp1s0"))

    def test_privileged_helper_limits_phone_actions(self):
        allowed = runpy.run_path(str(ROOT / "root/usr/libexec/infinityos-install-session"))["allowed"]
        with patch.dict(os.environ, {"PKEXEC_UID": "1000"}):
            self.assertTrue(allowed(["/usr/bin/python3", phone.HELPER, "--enable-firewall"]))
            self.assertTrue(allowed(["/usr/bin/python3", phone.HELPER, "--remove-firewall"]))
            self.assertFalse(allowed(["/usr/bin/python3", phone.HELPER, "--enable-firewall", "any"]))
            self.assertTrue(allowed(["rpm", "-e", "--", "gnome-shell-extension-gsconnect"]))


if __name__ == "__main__":
    unittest.main()
