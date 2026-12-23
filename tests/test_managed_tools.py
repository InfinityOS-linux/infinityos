import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_updater import updater
from test_install_auth import helper
import managed_tools as tools
import launcher_backend as catalog

ROOT = Path(__file__).resolve().parents[1]


class ManagedToolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.enterContext(patch.object(tools, 'PROVIEW', str(self.home / 'absent')))
        self.cli = self.home / '.local/bin/codex'
        self.pkg = self.home / '.local/lib/node_modules/@openai/codex'
        self.cli.parent.mkdir(parents=True)
        self.pkg.mkdir(parents=True)

    def cli_fixture(self, version='0.176.0'):
        entry = self.pkg / 'codex.js'
        entry.touch(mode=0o755)
        if not self.cli.is_symlink():
            self.cli.symlink_to(entry)
        (self.pkg / 'package.json').write_text(json.dumps({
            'name': '@openai/codex', 'version': version, 'bin': {'codex': 'codex.js'}}))

    def test_native_cli_is_never_replaced_or_queried(self):
        self.cli.touch(mode=0o755)
        with patch.object(tools, 'latest_cli') as fetch:
            self.assertEqual(tools.check_tools(self.home), ([], []))
            with self.assertRaises(ValueError):
                tools.update_cli('@openai/codex', '0.180.0', self.home)
            fetch.assert_not_called()

    def test_cli_upgrade_is_scoped_and_rechecked(self):
        self.cli_fixture()
        with patch.object(tools, 'latest_cli', return_value='0.180.0'), \
                patch.object(tools.subprocess, 'run', side_effect=lambda *a, **k: self.cli_fixture('0.180.0')) as run:
            updates, errors = tools.check_tools(self.home)
            self.assertFalse(errors)
            self.assertEqual(len(updates), 1)
            label, command = updater.install_commands(updates)[0]
            self.assertEqual(label, 'Codex CLI')
            self.assertNotIn('pkexec', command)
            tools.update_cli(*command[-2:], self.home)
            self.assertEqual(run.call_args.args[0][-1], '@openai/codex@0.180.0')
            self.assertIn(str(self.home / '.local'), run.call_args.args[0])
            self.assertEqual(tools.check_tools(self.home), ([], []))
            tools.update_cli('@openai/codex', '0.170.0', self.home)
            run.assert_called_once()

    def test_rejects_unmanaged_package_invalid_and_stale_targets(self):
        self.cli_fixture()
        with patch.object(tools, 'latest_cli', return_value='0.181.0'), patch.object(tools.subprocess, 'run') as run:
            for package, version in [('other', '1.2.3'), ('@openai/codex', 'latest'),
                                     ('@openai/codex', '0.180.0')]:
                with self.assertRaises(ValueError):
                    tools.update_cli(package, version, self.home)
            run.assert_not_called()

    def test_viewer_command_has_no_user_controlled_path(self):
        with patch.dict(os.environ, {'PKEXEC_UID': str(os.getuid())}):
            label, cmd = updater.install_commands([{'kind': 'InfinityApps Viewer'}])[0]
            self.assertEqual(label, 'Proview')
            self.assertEqual(cmd[0], 'pkexec')
            self.assertTrue(helper.allowed(['/usr/libexec/infinityos-update-proview', '--update']))
            self.assertFalse(helper.allowed(['/usr/libexec/infinityos-update-proview', '--update', '/tmp/app']))

    def test_viewer_verifies_before_replacing_and_skips_custom_versions(self):
        target = self.home / 'Proview.AppImage'
        script = self.home / 'update'
        source = (ROOT / 'root/usr/libexec/infinityos-install-proview').read_text()
        import re
        source = re.sub('previous=[a-f0-9]{64}', 'previous=' + hashlib.sha256(b'old').hexdigest(), source)
        source = re.sub('checksum=[a-f0-9]{64}', 'checksum=' + hashlib.sha256(b'new').hexdigest(), source)
        script.write_text(source.replace('/opt/proview', str(self.home)))
        script.chmod(0o755)
        curl = self.home / 'curl'
        curl.write_text('#!/bin/sh\nwhile [ "$1" != --output ]; do shift; done\nprintf %s "$PAYLOAD" > "$2"\n')
        curl.chmod(0o755)
        with patch.dict(os.environ, {'PATH': str(self.home) + ':' + os.defpath, 'PAYLOAD': 'bad'}), \
                patch.object(tools, 'PROVIEW', str(script)):
            target.write_bytes(b'custom')
            self.assertEqual(tools.check_tools(self.home), ([], []))
            target.write_bytes(b'old')
            rows, errors = tools.check_tools(self.home)
            self.assertFalse(errors)
            self.assertEqual(rows[0]['version'], '1.21')
            self.assertNotEqual(subprocess.run([script, '--update']).returncode, 0)
            self.assertEqual(target.read_bytes(), b'old')
            os.environ['PAYLOAD'] = 'new'
            subprocess.run([script, '--update'], check=True)
            self.assertEqual(target.read_bytes(), b'new')
            self.assertTrue(os.access(target, os.X_OK))
            self.assertEqual(tools.check_tools(self.home), ([], []))

    def test_heroic_and_xone(self):
        app = next(a for a in catalog.APPS if a.source == 'com.heroicgameslauncher.hgl')
        self.assertTrue(all(catalog.available(app, arch) for arch in ['aarch64', 'x86_64']))
        self.assertEqual(catalog.DRIVERS['xone'][4], '0.6.0')
