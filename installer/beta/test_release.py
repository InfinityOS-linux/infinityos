"""Contract tests for the official x64 base used by the beta branch."""
from pathlib import Path
import runpy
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

    def test_artifact_names(self):
        name='InfinityOS-2.2-Chroma-Installer-PC-Beta-x86_64-bbbbbbb-20261228.iso'
        self.assertEqual(publish.PC_FILE.fullmatch(name)[1],'2.2')
        for bad in ['../'+name,name.replace('-PC-','-VM-'),name+'.sha256']:
            self.assertIsNone(publish.PC_FILE.fullmatch(bad))
