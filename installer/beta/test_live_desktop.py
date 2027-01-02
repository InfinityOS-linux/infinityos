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

    def test_release_overlays_share_chroma(self):
        def stage(arch):
            build = self.app/arch
            build.mkdir()
            sp.run([BASE/'pc/stage', '2.1', arch], cwd=build, env=self.env, check=True)
            overlay = build/'updates'
            app = overlay/'usr/libexec/infinityos-chroma'
            self.assertEqual((app/'pc-image').read_text().strip(), arch)
            self.assertEqual((overlay/'etc/xdg/autostart/org.fedoraproject.welcome-screen.desktop').read_bytes(),
                             (BASE/'chroma.desktop').read_bytes())
            for path in (BASE/'locales').glob('*.json'):
                self.assertEqual((app/'locales'/path.name).read_bytes(), path.read_bytes())
            self.assertTrue(os.access(app/'launch', os.X_OK))
            self.assertTrue(os.access(app/'live-start', os.X_OK))
            for path in ('ui.py', 'widgets.py', 'engine.py', 'hardware.py', 'deploy', 'install-os.desktop',
                         'infinityos-installer-intro-logo.png', 'infinityos-installer-music.mp3'):
                self.assertEqual((app/path).read_bytes(), (BASE/path).read_bytes())
            self.assertEqual((app/'secure').exists(), arch == 'x86_64')
            self.assertEqual((build/'grub.cfg').exists(), arch == 'x86_64')
            return {p.relative_to(overlay): p.read_bytes() for p in overlay.rglob('*')
                    if p.is_file() and 'secure' not in p.parts and p.name != 'pc-image'}

        if not shutil.which('grub2-script-check', path=self.env['PATH']):
            # CI checks the generated GRUB config again in the Fedora x64 builder.
            checker = self.app/'grub2-script-check'
            checker.write_text('#!/bin/sh\ntest -s "$1"\n')
            checker.chmod(0o755)
        self.assertEqual(stage('aarch64'), stage('x86_64'))
        bad = sp.run([BASE/'pc/stage', '2.1', 'unknown'], cwd=self.app, capture_output=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse((self.app/'updates').exists())

    def test_single_live_filesystem(self):
        builder = (BASE/'pc/from-release').read_text()
        self.assertIn('! -e live/Chroma/system.tar.zst', builder)
        self.assertIn('LiveOS/squashfs.img', builder)
        self.assertNotIn('legacy-installer', (BASE/'pc/stage').read_text())

    def test_live_kernel_matches_only_the_right_architecture_and_version(self):
        builder = (BASE/'pc/from-release').read_text()
        verify = builder[builder.index('loader=live/boot/'):builder.index('app=updates/')]
        for arch, name in [('x86_64', 'vmlinuz'), ('aarch64', 'vmlinuz-dtbloader.efi'),
                           ('aarch64', 'vmlinuz')]:
            with self.subTest(arch=arch, name=name), tempfile.TemporaryDirectory() as work:
                root = Path(work)/'root'
                release = f'7.3.11-300.fc45.{arch}'
                loader = Path(work)/'live/boot'/arch/'loader/linux'
                module = root/'usr/lib/modules'/release/name
                boot = root/'boot'/f'vmlinuz-{release}'
                for path in (loader, module, boot):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'kernel')
                def check():
                    return sp.run(['bash', '-euc', verify], cwd=work, env=dict(self.env, arch=arch),
                                  capture_output=True).returncode
                self.assertEqual(check(), 0)
                loader.write_bytes(b'wrong image')
                self.assertNotEqual(check(), 0)
                loader.write_bytes(b'kernel')
                if arch == 'aarch64':
                    boot.write_bytes(b'wrong installed kernel')
                    self.assertNotEqual(check(), 0)
                    boot.write_bytes(b'kernel')
                module.unlink()
                self.assertNotEqual(check(), 0)

    def test_arm_install_source_accepts_only_the_live_release(self):
        root = self.app/'source'
        live = os.uname_result(('Linux', 'test', '7.3.11-300.fc45.aarch64', '', 'aarch64'))
        def mount(args, **kwargs):
            if args[0] == 'mount':
                module = root/'usr/lib/modules'/live.release/'vmlinuz-dtbloader.efi'
                module.parent.mkdir(parents=True)
                module.write_bytes(b'kernel')
            else:
                shutil.rmtree(root/'usr')
        with patch.object(engine, 'PC', True), patch.object(engine.os, 'uname', return_value=live), \
                patch.object(engine.tempfile, 'mkdtemp', return_value=str(root)), \
                patch.object(engine.sp, 'run', side_effect=mount):
            with engine.install_source() as source:
                self.assertEqual(source, str(root))
        self.assertFalse(root.exists())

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
