"""Test live launchers without starting the installer."""
import fcntl
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest

from unittest.mock import patch

import account
import engine

BASE = Path(__file__).resolve().parent


class LiveDesktop(unittest.TestCase):
    def test_pictures(self):
        self.assertEqual(len(account.AVATARS), 8)
        self.assertEqual(account.available_faces(), list(account.AVATARS))
        photos = {(account.FACES/f'{name}.jpg').read_bytes() for name in account.AVATARS}
        self.assertEqual(len(photos), 8)
        self.assertTrue(all(photo.startswith(b'\xff\xd8') and photo.endswith(b'\xff\xd9') for photo in photos))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name)
        shutil.copyfile(BASE/'install-os.desktop', self.app/'install-os.desktop')
        self.env = dict(os.environ, PATH=f'{self.app}:/usr/bin:/bin', HOME=str(self.app))
        for name, script in {
            'xdg-user-dir': 'echo "$HOME/Desktop"',
            'gio': 'echo "$@" >> "$HOME/metadata"',
            'launch': 'exit 0',
            'notify-send': 'echo "$@"',
        }.items():
            exe = self.app/name
            exe.write_text('#!/bin/bash\n'+script+'\n')
            exe.chmod(0o755)

    def script(self, name):
        return (BASE/name).read_text().replace('/usr/libexec/infinityos-chroma', str(self.app)).replace(
            '/run/initramfs/live', str(self.app))

    def test_order_and_trust(self):
        for run in range(2):
            sp.run(['bash','-c',self.script('live-start')], env=self.env, check=True, capture_output=True)
            self.assertTrue((self.app/'Desktop/Install OS.desktop').is_file())
            text = (self.app/'metadata').read_text()
            self.assertEqual(text.count('metadata::trusted true'), 1)
            self.assertIn('Install OS.desktop metadata::nautilus-icon-position 32,56', text)
            self.assertEqual(len(list((self.app/'Desktop').iterdir())), 1)
            target = self.app/'Desktop/Install OS.desktop'
            if run:
                self.assertEqual(target.read_text(), 'existing')
            else:
                self.assertEqual(target.read_bytes(), (BASE/'install-os.desktop').read_bytes())
                target.write_text('existing')

    def test_exclusive_launcher(self):
        script = self.script('launch').replace('/usr/bin/python3 -I', 'echo CHROMA')

        def run(mode):
            return sp.run(['bash','-c',script,'test',mode], env=self.env,
                          capture_output=True, text=True)

        self.assertEqual(run('legacy').returncode, 2)
        self.assertIn('CHROMA', run('chroma').stdout)
        with (self.app/'install-os.desktop').open() as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            self.assertIn('already open', run('chroma').stdout)

    def test_single_live_filesystem(self):
        builder = (BASE/'pc/from-release').read_text()
        self.assertIn('! -e live/Chroma/system.tar.zst', builder)
        self.assertIn('LiveOS/squashfs.img', builder)
        self.assertNotIn('legacy-installer', (BASE/'pc/stage').read_text())

    def test_wrong_live_kernel_unmounts_before_disk_changes(self):
        root = self.app/'source'
        root.mkdir()
        with patch.object(engine, 'PC', True), patch.object(engine.tempfile, 'mkdtemp', return_value=str(root)), \
                patch.object(engine.sp, 'run') as command:
            with self.assertRaisesRegex(ValueError, 'live kernel'):
                with engine.install_source():
                    self.fail('Mismatched kernel reached disk preparation')
        self.assertIn('loop,ro,nodev,nosuid,noexec', command.call_args_list[0].args[0])
        command.assert_called_with(['umount', str(root)], check=True)
        self.assertFalse(root.exists())
