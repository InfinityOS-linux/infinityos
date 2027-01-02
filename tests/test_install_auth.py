"""One polkit prompt per Apply without turning the helper into a root shell."""

import importlib.util
import io
import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'packages/infinity-setup/root/usr/share/infinityos/launcher_backend.py'
HELPER = ROOT / 'root/usr/libexec/infinityos-install-session'
backend_spec = importlib.util.spec_from_file_location('launcher_backend', SOURCE)
backend = importlib.util.module_from_spec(backend_spec)
backend_spec.loader.exec_module(backend)
helper = ModuleType('install_session')
exec(compile(HELPER.read_text(), str(HELPER), 'exec'), helper.__dict__)


class Input(io.StringIO):
    def close(self):
        self.contents = self.getvalue()
        super().close()


class InstallAuthTests(unittest.TestCase):
    def test_protected_desktop_apps_and_driver_allowlist(self):
        with patch.dict(os.environ, {'PKEXEC_UID': str(os.getuid())}):
            for package, app_id in [('chromium', 'org.chromium.Chromium'), ('flatseal', 'com.github.tchx84.Flatseal')]:
                self.assertFalse(helper.allowed(['rpm', '-e', '--', package]))
                self.assertFalse(helper.allowed(['flatpak', 'uninstall', '--system', '--noninteractive',
                                                 '--assumeyes', app_id]))
            for driver in ('xone', 'xpadneo', 'other'):
                self.assertEqual(helper.allowed(['/usr/bin/python3', '/usr/share/infinityos/launcher_backend.py',
                                                 '--install-driver', driver]), driver != 'other')

    def test_docker_group_is_only_for_the_authorizing_caller(self):
        user = helper.pwd.getpwuid(os.getuid()).pw_name
        with patch.dict(os.environ, {'PKEXEC_UID': str(os.getuid())}):
            self.assertTrue(helper.allowed(['gpasswd', '-a', user, 'docker']))
            self.assertTrue(helper.allowed(['groupadd', '--system', '-f', 'docker']))
            self.assertFalse(helper.allowed(['groupadd', '--system', '-f', 'other']))
            self.assertFalse(helper.allowed(['gpasswd', '-a', user + '2', 'docker']))
            self.assertFalse(helper.allowed(['gpasswd', '-a', user, 'wheel']))
            self.assertFalse(helper.allowed(['gpasswd', '-d', user, 'docker']))
            self.assertTrue(helper.allowed(['systemctl', 'enable', '--now', 'docker.service']))
            self.assertTrue(helper.allowed(['dnf', '--refresh', '--enablerepo=docker-ce-stable',
                                            '-y', 'install', 'docker-ce']))

    def test_authorization_diagnostics_do_not_corrupt_helper_messages(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'pkexec'
            executable.write_text('#!/usr/bin/env python3\n'
                                  'import json, sys\n'
                                  'print("Authorization agent diagnostic", file=sys.stderr, flush=True)\n'
                                  'print(json.dumps({"ready": True}), flush=True)\n'
                                  'for line in sys.stdin:\n'
                                  '    print(json.dumps({"returncode": 0}), flush=True)\n')
            executable.chmod(0o755)
            with patch.dict(os.environ, {'PATH': directory + os.pathsep + os.environ['PATH']}):
                with backend.privileged_transaction():
                    result = backend.run_privileged(['dnf', '-y', 'install', 'gamescope'])
            self.assertEqual(result.returncode, 0)

    def test_authorization_failure_preserves_its_diagnostic(self):
        process = SimpleNamespace(stdin=Input(), stdout=io.StringIO(''),
                                  stderr=io.StringIO('No authentication agent available\n'),
                                  wait=lambda timeout: 127)
        with patch.object(backend.subprocess, 'Popen', return_value=process):
            with backend.privileged_transaction():
                result = backend.run_privileged(['dnf', '-y', 'install', 'gamescope'])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('No authentication agent available', result.stderr)

    def test_one_authorization_process_handles_multiple_commands(self):
        process = SimpleNamespace(
            stdin=Input(),
            stdout=io.StringIO('{"ready": true}\n{"output": "installed"}\n{"returncode": 0}\n'
                               '{"output": "enabled"}\n{"returncode": 0}\n'),
            wait=lambda timeout: 0,
        )
        with patch.object(backend.subprocess, 'Popen', return_value=process) as popen:
            with backend.privileged_transaction():
                backend._run(['pkexec', 'dnf', '-y', 'install', 'gamescope'])
                backend._run(['pkexec', '/usr/libexec/infinityos-tv-control',
                              'activate', 'steam', '1000'])
        popen.assert_called_once()
        self.assertEqual([json.loads(line) for line in process.stdin.contents.splitlines()], [
            ['dnf', '-y', 'install', 'gamescope'],
            ['/usr/libexec/infinityos-tv-control', 'activate', 'steam', '1000'],
        ])

    def test_helper_accepts_installer_actions_and_rejects_arbitrary_root_commands(self):
        with patch.dict(os.environ, {'PKEXEC_UID': str(os.getuid())}):
            self.assertTrue(helper.allowed(['dnf', '-y', 'install', 'gamescope']))
            self.assertTrue(helper.allowed(['/usr/libexec/infinityos-tv-control',
                                            'activate', 'steam', str(os.getuid())]))
            self.assertTrue(helper.allowed(['/usr/libexec/infinityos-upgrade-system']))
            self.assertFalse(helper.allowed(['sh', '-c', 'touch /root/exposed']))
            self.assertFalse(helper.allowed(['dnf', '-y', 'remove', 'kernel']))
            self.assertFalse(helper.allowed(['rpm', '-e', '--', 'kernel']))
            self.assertFalse(helper.allowed(['flatpak', 'uninstall', '--system',
                                             '--noninteractive', '--assumeyes', 'org.gnome.Software']))
            self.assertFalse(helper.allowed(['/usr/libexec/infinityos-tv-control',
                                             'activate', 'steam', '9999']))

    def test_downloaded_packages_must_stay_in_their_owned_temporary_directory(self):
        with patch.dict(os.environ, {'PKEXEC_UID': str(os.getuid())}), \
             tempfile.TemporaryDirectory(prefix='infinity-setup-', dir='/tmp') as directory:
            package = Path(directory) / 'photo.rpm'
            package.write_bytes(b'rpm')
            self.assertTrue(helper.allowed(['dnf', '-y', 'install', str(package)]))
            self.assertFalse(helper.allowed(['dnf', '-y', 'install', '/tmp/photo.rpm']))

    def test_authorization_is_not_retained_after_apply(self):
        policy = ET.parse(ROOT / 'root/usr/share/polkit-1/actions/org.infinityos.install-session.policy')
        action = policy.find("./action[@id='org.infinityos.install-session']")
        self.assertEqual(action.findtext('./defaults/allow_active'), 'auth_admin')
        self.assertEqual(action.find("./annotate[@key='org.freedesktop.policykit.exec.path']").text,
                         '/usr/libexec/infinityos-install-session')

    def test_cancelled_authorization_is_not_requested_again_in_the_same_apply(self):
        process = SimpleNamespace(stdin=Input(), stdout=io.StringIO(''), wait=lambda timeout: 126)
        with patch.object(backend.subprocess, 'Popen', return_value=process) as popen:
            with backend.privileged_transaction():
                first = backend.run_privileged(['dnf', '-y', 'install', 'mpv'])
                second = backend.run_privileged(['dnf', '-y', 'install', 'gamescope'])
        self.assertNotEqual(first.returncode, 0)
        self.assertNotEqual(second.returncode, 0)
        popen.assert_called_once()


if __name__ == '__main__':
    unittest.main()
