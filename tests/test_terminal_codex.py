import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


LAUNCHER = (Path(__file__).resolve().parents[1]
            / 'packages/infinity-terminal/root/usr/libexec/infinityos/codex-launch')


CONFIG = Path(__file__).resolve().parents[1] / 'packages/infinity-config/root/usr/share/infinityos'
sys.path.insert(0, str(CONFIG))
import config_ai_access as access


class FolderAccessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = self.home = Path(temporary.name).resolve()
        env = patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / 'settings'),
                         XDG_RUNTIME_DIR=str(home), PATH=os.defpath, INFINITYOS_FOCUS_CODEX='')
        env.start()
        self.addCleanup(env.stop)
        self.request = home / 'infinityos-focus-codex'
        self.launcher = home / 'usr/libexec/infinityos/codex-launch'
        self.launcher.parent.mkdir(parents=True)
        shutil.copy(LAUNCHER, self.launcher)
        helper = home / 'usr/share/infinityos/config_ai_access.py'
        helper.parent.mkdir(parents=True)
        shutil.copy(access.__file__, helper)
        cli = home / '.local/bin/codex'
        cli.parent.mkdir(parents=True)
        cli.write_text('#!/bin/sh\nfor arg do printf "%s\\0" "$arg"; done\n')
        cli.chmod(0o755)

    def launch(self, *args):
        with subprocess.Popen(['bash', str(self.launcher), *args], cwd=self.home,
                              stdout=subprocess.PIPE) as process:
            output, _ = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0)
            return output

    def restart(self, command, **kwargs):
        self.assertEqual(command, ['systemctl', '--user', 'restart', 'ghostty.service'])
        token = self.request.read_text().strip()
        self.assertTrue(token)
        with patch.dict(os.environ, INFINITYOS_FOCUS_CODEX=token):
            self.argv = self.launch()

    def test_apply_prepares_new_tab_with_exact_paths_and_can_revoke(self):
        first = self.home / 'NVMe $(touch bad) *'
        second = self.home / 'Łódź'
        first.mkdir()
        second.mkdir()
        alias = self.home / 'alias'
        alias.symlink_to(first)
        folders = dict(access.check_folder(p) for p in (first, alias, second))
        self.assertEqual(len(folders), 2)
        with patch.object(access.subprocess, 'run', side_effect=self.restart) as restart:
            self.assertTrue(access.save_and_restart(folders))
            restart.assert_called_once()
            self.assertEqual(self.argv, b'--add-dir\0' + os.fsencode(first) + b'\0--add-dir\0' +
                             os.fsencode(second) + b'\0')
            self.assertTrue(access.save_and_restart({}))
            self.assertEqual(self.argv, b'')
        self.assertFalse((self.home / 'bad').exists())
        self.assertFalse(self.request.exists())
        self.assertEqual(access.settings_file().stat().st_mode & 0o777, 0o600)
        self.assertEqual(access.read_folders(), {})

    def test_unavailable_changed_and_redirected_folders_are_skipped(self):
        drive = self.home / 'drive'
        drive.mkdir()
        path, fsid = access.check_folder(drive)
        with patch.object(access.subprocess, 'run', side_effect=OSError):
            self.assertFalse(access.save_and_restart({path: fsid}))
        self.assertFalse(self.request.exists())
        self.assertEqual(access.read_folders(), {path: fsid})
        self.assertEqual(access.folder_status({path: fsid + 1}), {path: False})
        self.assertEqual(self.launch('--yolo'), b'--yolo\0')
        drive.rmdir()
        self.assertEqual(self.launch(), b'')
        drive.symlink_to(self.home)
        self.assertEqual(self.launch(), b'')
        drive.unlink()
        drive.mkdir()
        self.assertEqual(self.launch(), b'--add-dir\0' + os.fsencode(drive) + b'\0')

    def test_invalid_folders_and_unconfirmed_restart(self):
        with self.assertRaises(ValueError):
            access.check_folder('/')
        with patch.object(os, 'access', return_value=False), self.assertRaises(ValueError):
            access.check_folder(self.home)
        with patch.object(access.subprocess, 'run'), patch.object(access.time, 'monotonic', side_effect=[0, 11]):
            self.assertFalse(access.save_and_restart({}))
        self.assertFalse(self.request.exists())
        access.settings_file().write_text(json.dumps({'--yolo': 1}))
        self.assertEqual(self.launch(), b'')


class TerminalCodexTests(unittest.TestCase):
    def test_pinned_launcher_scopes_npm_prefix_to_the_managed_cli(self):
        for install_type in ('npm', 'native', 'system'):
            with self.subTest(install_type=install_type), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                prefix = home / '.local'
                local_cli = prefix / 'bin/codex'
                local_cli.parent.mkdir(parents=True)
                system_cli = home / 'system/bin/codex'
                system_cli.parent.mkdir(parents=True)
                system_cli.write_text('#!/bin/sh\nexit 1\n')
                system_cli.chmod(0o755)
                cli = local_cli
                if install_type == 'npm':
                    cli = prefix / 'lib/node_modules/@openai/codex/bin/codex.js'
                    cli.parent.mkdir(parents=True)
                    local_cli.symlink_to(cli)
                elif install_type == 'system':
                    cli = system_cli
                cli.write_text('#!/bin/sh\nprintf "%s\\n" "$NPM_CONFIG_PREFIX" '
                               '"$npm_config_prefix" "$(command -v codex)" "$@"\n')
                cli.chmod(0o755)
                env = dict(os.environ, HOME=directory,
                           PATH=f'{system_cli.parent}:{os.defpath}',
                           NPM_CONFIG_PREFIX='/usr/local', npm_config_prefix='/usr/local')

                result = subprocess.run(['bash', LAUNCHER, '--yolo', 'a prompt'], env=env,
                                        capture_output=True, text=True, check=True)

                expected_prefix = str(prefix) if install_type == 'npm' else '/usr/local'
                expected_path = local_cli if install_type == 'npm' else system_cli
                self.assertEqual(result.stdout.splitlines(),
                                 [expected_prefix, expected_prefix, str(expected_path),
                                  '--yolo', 'a prompt'])
