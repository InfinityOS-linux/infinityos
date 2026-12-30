"""Firmware and boot menu checks using temporary files only."""
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import tempfile
import unittest

from engine import check_firmware

BASE = Path(__file__).resolve().parent
SECURE = BASE / 'secure'
ROOT = BASE.parents[1] / 'root/usr/libexec'


class Firmware(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.flag = base/'SecureBoot'
        self.payload = base/'secure'
        self.lockdown = base/'lockdown'

    def check(self):
        check_firmware(self.flag, self.payload, self.lockdown)

    def test_legacy_rejects_secure_boot(self):
        self.flag.write_bytes(b'attr\x00')
        self.check()
        for state in (b'attr\x01', b'attr', b'attr\xff'):
            self.flag.write_bytes(state)
            with self.assertRaises(ValueError):
                self.check()

    def test_secure_requires_active_firmware_and_lockdown(self):
        self.payload.mkdir()
        (self.payload/'SHA256SUMS').write_text(
            'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  test\n')
        (self.payload/'test').touch()
        with self.assertRaises(ValueError):
            self.check()
        self.flag.write_bytes(b'attr\x01')
        with self.assertRaises(ValueError):
            self.check()
        self.lockdown.write_text('[none] integrity confidentiality')
        with self.assertRaises(ValueError):
            self.check()
        self.lockdown.write_text('none [integrity] confidentiality')
        self.check()
        self.lockdown.write_text('none integrity [confidentiality]')
        self.check()
        self.flag.write_bytes(b'attr\x00')
        with self.assertRaises(ValueError):
            self.check()
        self.flag.write_bytes(b'attr\x01')
        (self.payload/'test').write_bytes(b'damaged')
        with self.assertRaises(sp.CalledProcessError):
            self.check()


    def test_pc_menu_redirect(self):
        # Exercise the GRUB-compatible conditional with stubbed EFI operations.
        loader = self.payload / 'refind_x64.efi'
        redirect = (BASE/'pc/redirect.cfg').read_text().replace(
            '/EFI/BOOT/refind_x64.efi', '"$loader"')
        script = '''
shim_lock=$1 lockdown=$2 loader=$3 result=$4
chainloader() { echo attempt; return "$result"; }
boot() { echo refind; exit 0; }
''' + redirect + '\necho signed'

        def run(shim='', lock='', result=0):
            return sp.check_output(['bash', '-c', script, 'test', shim, lock,
                                    loader, str(result)], text=True).splitlines()

        self.assertEqual(run(), ['signed'])
        loader.parent.mkdir(exist_ok=True)
        loader.touch()
        for flags in [('y', ''), ('', 'y'), ('y', 'y')]:
            self.assertEqual(run(*flags), ['signed'])
        self.assertEqual(run(result=1), ['attempt', 'signed'])
        self.assertEqual(run(), ['attempt', 'refind'])


class Menu(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.esp = Path(tmp.name)
        self.primary = self.esp/'EFI/fedora/grub.cfg'
        self.fallback = self.esp/'EFI/BOOT/grub.cfg'
        for folder in ('os','EFI/refind/infinity-theme/icons','EFI/fedora','EFI/BOOT','tv'):
            (self.esp/folder).mkdir(parents=True)
        for version in ('7.3.8-1.fc45.x86_64','7.3.11-1.fc45.x86_64'):
            for path in (f'vmlinuz-{version}',f'initramfs-{version}.img'):
                (self.esp/'os'/path).write_text('fixture')
        self.write_menu = runpy.run_path(str(SECURE/'infinityos-signed-menu'))['write']
        (self.esp/'cmdline').write_text('root=UUID=1234 ro rootflags=subvol=root quiet')

    def generate(self):
        sp.run(['bash',ROOT/'infinityos-refind-config',self.esp,self.esp/'cmdline',
                self.esp/'ready', self.esp/'tv', self.esp/'next'],check=True)
        self.write_menu(self.esp)
        self.assertEqual(self.primary.read_bytes(), self.fallback.read_bytes())
        if shutil.which('grub2-script-check'):
            sp.run(['grub2-script-check',self.primary],check=True)
        return self.primary.read_text()

    def test_current_previous_and_snapshot_default(self):
        menu = self.generate()
        self.assertIn('rootflags=subvol=root',menu)
        self.assertIn('systemd.unit=infinityos-backups.target',menu)
        self.assertLess(menu.index('vmlinuz-7.3.11'),menu.index('vmlinuz-7.3.8'))
        (self.esp/'ready').touch()
        self.assertNotIn('rootflags=subvol=root', self.generate())
        (self.esp/'os/initramfs-7.3.11-1.fc45.x86_64.img').unlink()
        with self.assertRaises(FileNotFoundError):
            self.write_menu(self.esp)
        self.assertNotIn('7.3.11',self.generate())

    def test_encrypted_boot_arguments(self):
        args = ['rd.luks.uuid=luks-' + id for id in
                ('11111111-2222-3333-4444-555555555555', '11111111-2222-3333-4444-666666666666')]
        args.append('rd.vconsole.keymap=us')
        cmd = self.esp/'cmdline'
        cmd.write_text(cmd.read_text() + ' ' + ' '.join(args))
        for _ in range(2):
            signed = self.generate()
            refind = (self.esp/'EFI/refind/refind.conf').read_text()
            for menu, prefix in [(signed, 'linux '), (refind, 'options ')]:
                entries = [line for line in menu.splitlines() if line.strip().startswith(prefix)]
                self.assertTrue(entries)
                for entry in entries:
                    for arg in args:
                        self.assertIn(arg, entry)
            (self.esp/'ready').touch()

    def test_tv_selection(self):
        (self.esp/'next').write_text('steam\n')
        (self.esp/'tv/steam').write_text('yes')
        (self.esp/'EFI/refind/infinity-theme/icons/os_infinityos_steam.png').write_text('icon')
        menu = self.generate()
        self.assertIn('set default=2\n',menu)
        self.assertIn('systemd.unit=infinityos-tv@steam.target',menu)

    def test_missing_recovery_does_not_replace_working_config(self):
        old = self.generate()
        ref = self.esp/'EFI/refind/refind.conf'
        ref.write_text(ref.read_text().split('menuentry "Backups"')[0])
        with self.assertRaises(ValueError):
            self.write_menu(self.esp)
        self.assertEqual(self.primary.read_text(),old)
        self.assertEqual(self.fallback.read_text(),old)


if __name__ == '__main__':
    unittest.main()
