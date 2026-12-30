"""Exercise the EFI update transaction without touching the host boot partition."""
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
UPDATER = ROOT / 'packages/infinity-updater'
HELPER = UPDATER / 'root/usr/libexec/infinityos-sync-initramfs'


class EfiUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.boot = Path(tmp.name)
        self.esp = self.boot / 'efi/os'
        self.esp.mkdir(parents=True)
        self.refresh = runpy.run_path(str(HELPER))['refresh']
        self.versions = ['7.3.9', '7.3.10', '7.3.11']
        self.images = []
        for v in self.versions:
            (self.esp / f'vmlinuz-{v}').write_bytes(b'kernel')
            image = self.esp / f'initramfs-{v}.img'
            image.write_bytes(b'old' * 100)
            (self.boot / image.name).write_bytes(v.encode().ljust(305, b'x'))
            self.images.append(image)

    def test_posttrans_only_syncs_after_dracut_succeeds(self):
        spec = (UPDATER / 'infinity-updater.spec').read_text()
        self.assertIn('dracut --regenerate-all --force || exit 1\n    /usr/libexec/' + HELPER.name, spec)
        self.assertIn('/usr/libexec/' + HELPER.name, spec.split('%files')[1])
        self.assertTrue(HELPER.stat().st_mode & 0o111)

    def test_refresh_existing_pairs_only(self):
        for v in ['0-rescue-test', 'unpaired']:
            name = f'initramfs-{v}.img'
            (self.boot / name).write_bytes(b'new')
            (self.esp / name).write_bytes(b'original')
        (self.esp / 'vmlinuz-0-rescue-test').write_bytes(b'rescue')
        self.refresh(self.boot, self.versions[-1])
        for image in self.images:
            self.assertEqual(image.read_bytes(), (self.boot / image.name).read_bytes())
        for v in ['0-rescue-test', 'unpaired']:
            self.assertEqual((self.esp / f'initramfs-{v}.img').read_bytes(), b'original')

    @patch('shutil.disk_usage')
    def test_low_space_and_version_order(self, usage):
        usage.return_value.free = 30
        self.refresh(self.boot, '7.3.11')
        for image in self.images:
            self.assertEqual(image.read_bytes(), (self.boot / image.name).read_bytes())
        self.assertFalse(list((self.boot / '.infinityos-efi').iterdir()))

    @patch('shutil.disk_usage')
    def test_insufficient_space_and_running_fallback_leave_images_untouched(self, usage):
        for free, running in [(10, '7.3.11'), (30, '7.3.9')]:
            usage.return_value.free = free
            with self.assertRaises(OSError):
                self.refresh(self.boot, running)
            for image in self.images:
                self.assertEqual(image.read_bytes(), b'old' * 100)

    @patch('shutil.disk_usage')
    def test_failed_primary_write_restores_fallback(self, usage):
        usage.return_value.free = 30
        original = self.refresh.__globals__['install']
        def fail_primary(src, dst):
            if dst == self.images[-1]:
                self.assertFalse(self.images[0].exists())
                raise OSError('write failed')
            original(src, dst)
        with patch.dict(self.refresh.__globals__, install=fail_primary), self.assertRaises(OSError):
            self.refresh(self.boot, '7.3.11')
        for image in self.images:
            self.assertEqual(image.read_bytes(), b'old' * 100)

    def test_restore_interrupted_staging_before_preflight(self):
        saved = self.boot / '.infinityos-efi'
        saved.mkdir()
        image = self.images[0]
        image.rename(saved / image.name)
        partial = self.esp / ".infinity-initrd-interrupted"
        partial.write_bytes(b"partial")
        (self.boot / self.images[-1].name).write_bytes(b'')
        with self.assertRaises(OSError):
            self.refresh(self.boot, '7.3.11')
        self.assertFalse(partial.exists())
        self.assertEqual(image.read_bytes(), b'old' * 100)

    def test_short_write_keeps_previous_image(self):
        with patch('shutil.copyfileobj'), self.assertRaises(OSError):
            self.refresh(self.boot, '7.3.11')
        self.assertFalse(list(self.esp.glob('.infinity-initrd-*')))
        for image in self.images:
            self.assertEqual(image.read_bytes(), b'old' * 100)


class EfiSpaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.boot = Path(tmp.name)
        self.esp = self.boot / 'efi/os'
        self.esp.mkdir(parents=True)
        self.trim = runpy.run_path(str(HELPER.with_name('infinityos-trim-efi')))['trim_duplicates']
        self.versions = ['7.3.9', '7.3.10', '7.3.11']
        for v in self.versions:
            self.add_pair(v)
        mock = patch('shutil.disk_usage')
        self.usage = mock.start().return_value
        self.addCleanup(mock.stop)
        self.usage.free = 1024

    def add_pair(self, version):
        for name in (f'vmlinuz-{version}', f'initramfs-{version}.img'):
            for directory in (self.esp, self.boot):
                (directory / name).write_bytes(name.encode())

    def test_release_space_and_keep_boot_originals(self):
        self.add_pair('0-rescue-test')
        originals = {p.name: p.read_bytes() for p in self.boot.iterdir() if p.is_file()}
        self.assertTrue(self.trim(self.boot, '7.3.11'))
        self.assertFalse(self.trim(self.boot, '7.3.11'))
        for name, contents in originals.items():
            self.assertEqual((self.boot / name).read_bytes(), contents)
            self.assertEqual((self.esp / name).exists(), '7.3.9' not in name)

    def test_running_older_kernel_and_newest_stay_in_menu(self):
        self.assertTrue(self.trim(self.boot, '7.3.9'))
        menu = self.boot / 'efi/EFI/refind'
        menu.mkdir(parents=True)
        cmdline = self.boot / 'cmdline'
        cmdline.write_text('root=UUID=test ro')
        subprocess.run(['bash', ROOT / 'root/usr/libexec/infinityos-refind-config',
                        self.boot / 'efi', cmdline, self.boot / 'ready'], check=True)
        contents = (menu / 'refind.conf').read_text()
        self.assertIn('initramfs-7.3.9.img', contents)
        self.assertIn('initramfs-7.3.11.img', contents)
        self.assertNotIn('7.3.10', contents)

    def test_preserve_nonidentical_or_missing_files_and_incomplete_pairs(self):
        for path in [self.boot/'vmlinuz-7.3.9', self.boot/'initramfs-7.3.9.img',
                     self.boot/'vmlinuz-7.3.10', self.esp/'initramfs-7.3.11.img']:
            with self.subTest(path=path):
                data = path.read_bytes()
                path.write_bytes(b'other')
                self.assertFalse(self.trim(self.boot, '7.3.11'))
                path.unlink()
                self.assertFalse(self.trim(self.boot, '7.3.11'))
                path.write_bytes(data)
        self.assertEqual(len(list(self.esp.iterdir())), 6)

    def test_preserve_all_when_another_pair_fits(self):
        self.usage.free = 256 * 1024**2
        self.assertFalse(self.trim(self.boot, '7.3.11'))
        self.assertEqual(len(list(self.esp.iterdir())), 6)

    def test_updater_ships_and_runs_both_hooks(self):
        spec = (UPDATER / 'infinity-updater.spec').read_text()
        hook = 'usr/lib/kernel/install.d/96-infinityos-esp.install'
        self.assertIn('/' + hook, spec.split('%files')[1])
        self.assertIn(hook, (ROOT/'packages/build-rpm.sh').read_text())
        self.assertIn('/usr/libexec/infinityos-trim-efi', (ROOT/'root'/hook).read_text())
        self.assertIn('/usr/libexec/infinityos-trim-efi', spec.split('%files')[1])
        self.assertIn('/usr/libexec/infinityos-trim-efi', spec.split('%posttrans')[1].split('%files')[0])
