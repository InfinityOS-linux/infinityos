"""Exercise the EFI update transaction without touching the host boot partition."""
import runpy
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
