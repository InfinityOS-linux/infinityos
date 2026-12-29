"""Contract tests for the official x64 base used by the beta branch."""
from pathlib import Path
import runpy
import tempfile
import unittest

import publish

fetch = runpy.run_path(str(Path(__file__).parent/'pc/fetch-base.py'))


class BaseImage(unittest.TestCase):
    def test_strict_official_origin_and_revision(self):
        rev='b'*40
        name='InfinityOS-2.1-Fedora45-GNOME51-x86_64-bbbbbbb-20261228.iso'
        entry=dict(filename=name,bytes=100,sha256='a'*64,
                   url=f"{fetch['ORIGIN']}/releases/{rev}/{name}")
        def check(**updates):
            return fetch['image'](dict(revision=rev,images=dict(x64=dict(entry,**updates))))
        self.assertEqual(check(),entry)
        for override in [dict(url='https://example.net/'+name),dict(sha256='0'),
                         dict(filename=name.replace('x86_64','aarch64')),dict(bytes=0),
                         dict(filename=name.replace('bbbbbbb','aaaaaaa'))]:
            with self.subTest(override=override),self.assertRaises(ValueError):
                check(**override)

    def test_padding_beyond_backup_gpt(self):
        finish = runpy.run_path(str(Path(__file__).parent/'pc/finish-image.py'))['finish']
        end = 32 * 2048
        data = bytearray(end)
        data[512:520] = data[-512:-504] = b'EFI PART'
        data[544:552] = (end // 512 - 1).to_bytes(8, 'little')
        data[32768:32775] = b'\x01CD001\x01'
        data[32848:32852] = (end // 2048).to_bytes(4, 'little')
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory)/'test.iso'
            for padding in (0, 60 * 512, 300 * 1024):
                image.write_bytes(data + bytes(padding))
                finish(image)
                self.assertEqual(image.read_bytes(), data)
            for bad in (data + b'x', data[:-512], data[:-512] + bytes(512)):
                image.write_bytes(bad)
                with self.assertRaises(ValueError):
                    finish(image)
                self.assertEqual(image.read_bytes(), bad)

    def test_artifact_names(self):
        name='InfinityOS-2.2-Chroma-Installer-PC-Beta-x86_64-bbbbbbb-20261228.iso'
        self.assertEqual(publish.PC_FILE.fullmatch(name)[1],'2.2')
        for bad in ['../'+name,name.replace('-PC-','-VM-'),name+'.sha256']:
            self.assertIsNone(publish.PC_FILE.fullmatch(bad))
