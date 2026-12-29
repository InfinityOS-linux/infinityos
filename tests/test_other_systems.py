"""EFI scan fixtures. No host ESP, firmware variables or block devices needed."""
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
efi = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-efi-entries'))
WINDOWS = '/EFI/Microsoft/Boot/bootmgfw.efi'
GUID = '40C86B99-ABCD-1234-B098-47C228D002D3'
HEADER = 'menuentry "Launch system" {\n    submenuentry "Kernel" {\n    }\n}\n'
TAIL = 'menuentry "Recovery" {\n}\nmenuentry "Personal" {\n}\n'


def disk(device='/dev/nvme0n1p1', guid=GUID, **changes):
    return dict(type='disk', rm=False, tran='nvme', children=[dict(
        type='part', path=device, fstype='vfat', parttype=efi['ESP_TYPE'],
        partuuid=guid.lower(), uuid='abba-ed01')]) | changes


class TestEntries(unittest.TestCase):
    def scan(self, disks, signed=False, paths=(WINDOWS,)):
        return efi['discover'](disks, '/dev/nvme0n1p1', signed, lambda dev, path: path in paths)

    def test_windows_on_shared_and_second_disk(self):
        for device in ('/dev/nvme0n1p1', '/dev/sda2'):
            entries = self.scan([disk(device)])
            ref = efi['render'](entries, False)
            self.assertIn('menuentry "Windows"', ref)
            self.assertIn(f'volume {GUID}\n    loader {WINDOWS}', ref)
            self.assertLess(ref.index('icon '), ref.index('volume '))
            self.assertEqual(len(self.scan([disk(device),disk(device)])), 1)
        two = efi['render'](self.scan([disk(), disk('/dev/sda2', '51' + GUID[2:])]), False)
        self.assertEqual(two.count('menuentry "Windows '), 2)
        self.assertIn('Windows 51C86B99', two)

    def test_internal_esp_only_and_no_untrusted_strings(self):
        bad = [disk(rm=True), disk(tran='usb'), disk(type='loop'), disk(guid=GUID + '\nloader bad'),
               disk('/dev/../bad')]
        for attr in ['fstype', 'parttype', 'type']:
            d = disk()
            d['children'][0][attr] = 'bad'
            bad.append(d)
        self.assertEqual(self.scan(bad), [])
        self.assertEqual(self.scan([disk()], paths=['/EFI/BOOT/BOOTX64.EFI']), [])
        self.assertEqual(self.scan([disk()], True, ['/EFI/fedora/shimx64.efi']), [])
        entries = self.scan([disk()], paths=[WINDOWS, '/EFI/ubuntu/grubx64.efi', '/EFI/ubuntu/shimx64.efi'])
        self.assertEqual([e[0] for e in entries], ['Windows', 'Ubuntu'])
        self.assertEqual(entries[1][-1], '/EFI/ubuntu/shimx64.efi')

    def test_bad_disk_and_chroma_shim_cannot_hide_or_impersonate_windows(self):
        def probe(device, path):
            if device == '/dev/sdb1':
                raise TimeoutError('busy')
            return path in (WINDOWS, '/EFI/fedora/shimx64.efi')
        result = efi['discover']([disk('/dev/sdb1'), disk('/dev/sda1')], '/dev/nvme0n1p1',
                                 True, probe, chroma=lambda dev: True)
        self.assertEqual([entry[0] for entry in result], ['Windows'])

    def test_efi_header_must_be_an_x64_application(self):
        header = bytearray(512)
        header[:2] = b'MZ'
        struct.pack_into('<I', header, 60, 128)
        header[128:134] = b'PE\0\0\x64\x86'
        header[152:154] = b'\x0b\x02'
        header[220] = 10
        self.assertTrue(efi['efi_application'](header))
        self.assertFalse(efi['efi_application'](header[:190]))
        header[220] = 11
        self.assertFalse(efi['efi_application'](header))
        struct.pack_into('<I', header, 60, 2**32-1)
        self.assertFalse(efi['efi_application'](header))

    def test_both_menu_copies_and_regeneration(self):
        for signed in (False, True):
            with tempfile.TemporaryDirectory() as directory:
                esp = Path(directory)
                files = ['fedora/grub.cfg','BOOT/grub.cfg'] if signed else ['refind/refind.conf','BOOT/refind.conf']
                menus = [esp/'EFI'/name for name in files]
                original = "set default=1\nmenuentry 'Linux' {\n  echo Linux\n}\n" if signed else HEADER + TAIL
                for path in menus:
                    path.parent.mkdir(parents=True)
                    path.write_text(original)
                entries = self.scan([disk()], signed)
                efi['apply'](esp, esp, entries, signed)
                first = menus[0].read_text()
                efi['apply'](esp, esp, entries, signed)
                efi['apply'](esp, esp, [], signed)
                self.assertEqual([p.read_text() for p in menus], [first, first])
                self.assertEqual(first.count(WINDOWS), 1)
                block = (esp/('other-systems.grub' if signed else 'other-systems.refind')).read_text()
                self.assertIn(block, first)
                if signed:
                    self.assertTrue(first.startswith(original))
                    self.assertIn('--set=other ABBA-ED01', block)
                    self.assertIn('chainloader ($other)' + WINDOWS, block)
                    if shutil.which('grub2-script-check'):
                        subprocess.run(['grub2-script-check', menus[0]], check=True)
                else:
                    self.assertTrue(first.startswith(HEADER))
                    self.assertTrue(first.endswith(TAIL))
                    menus[1].write_text(efi['START'])
                    with self.assertRaises(ValueError):
                        efi['apply'](esp, esp, self.scan([disk('/dev/sda2', '55'+GUID[2:])]), signed)
                    self.assertEqual(menus[0].read_text(), first)
