"""Test live launchers without starting either real installer."""
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import tempfile
import unittest

import account

BASE = Path(__file__).resolve().parent


class LiveDesktop(unittest.TestCase):
    def test_pictures(self):
        self.assertEqual(len(account.AVATARS), 8)
        self.assertEqual(account.available_faces(), list(account.AVATARS))
        photos = {(account.FACES/f'{name}.jpg').read_bytes() for name in account.AVATARS}
        self.assertEqual(len(photos), 8)
        self.assertTrue(all(photo.startswith(b'\xff\xd8') and photo.endswith(b'\xff\xd9') for photo in photos))

    def test_legacy_icon(self):
        shape = (BASE/'install-os.svg').read_text()
        mono = (BASE/'legacy-installer.svg').read_text()
        color = r'#[0-9a-f]{6}'
        self.assertEqual(re.sub(color, '', shape), re.sub(color, '', mono))
        for value in re.findall(color, mono):
            self.assertEqual(value[1:3] * 3, value[1:])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name)
        for file in ('install-os.desktop', 'legacy-installer.desktop'):
            shutil.copyfile(BASE/file, self.app/file)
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
            self.assertEqual(text.count('metadata::trusted true'), 2)
            self.assertIn('Install OS.desktop metadata::nautilus-icon-position 32,56', text)
            self.assertIn('Legacy Installer.desktop metadata::nautilus-icon-position 32,184', text)
            target = self.app/'Desktop/Legacy Installer.desktop'
            if run:
                self.assertEqual(target.read_text(), 'existing')
            else:
                self.assertEqual(target.read_bytes(), (BASE/'legacy-installer.desktop').read_bytes())
                target.write_text('existing')

    def test_lock_and_secure_boot(self):
        flag = self.app/'flag'
        script = re.sub(r'flag=/sys/.*', 'flag='+str(flag), self.script('launch'))
        script = script.replace('/usr/libexec/infinityos-liveinst', 'echo LEGACY').replace(
            '/usr/bin/python3 -I', 'echo CHROMA')

        def run(mode):
            return sp.run(['bash','-c',script,'test',mode], env=self.env,
                          capture_output=True, text=True).stdout

        flag.write_bytes(b'attr\x01')
        self.assertIn('Secure Boot', run('legacy'))
        flag.write_bytes(b'attr\x00')
        self.assertEqual(run('legacy').strip(), 'LEGACY')
        with (self.app/'install-os.desktop').open() as guard:
            fcntl.flock(guard, fcntl.LOCK_SH)
            self.assertIn('Close Install OS', run('legacy'))
            self.assertIn('CHROMA', run('chroma'))
            fcntl.flock(guard, fcntl.LOCK_EX)
            self.assertIn('Close Legacy Installer', run('chroma'))
