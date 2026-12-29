from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
selector = runpy.run_path(str(ROOT / 'scripts/select-stable-mesa'))


class StableMesaTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'infinityos.xml'
        self.original = (ROOT / 'repositories/infinityos.xml').read_bytes()
        self.path.write_bytes(self.original)

    def test_selects_both_drivers_preserving_rpm_keys_and_other_repos(self):
        def query(arch, args, names):
            self.assertEqual(arch, 'aarch64')
            if 'mesa-filesystem' in names:
                self.assertEqual(args, ['--repo=fedora', '--repo=updates'])
                return {'mesa-filesystem': '26.3.2'}
            if selector['MIRRORS'][0] in args[0]:
                return {names[0]: '26.3.2', names[1]: '26.3.3'}
            return dict.fromkeys(names, '26.3.2')
        selector['select'](self.path, 'aarch64', query)
        xml = ET.fromstring(self.original)
        target = xml.find("./repository[@alias='infinity-build-rpmfusion-free-updates']")
        target.attrib.pop('sourcetype')
        target.find('source').set('path', selector['MIRRORS'][1] + '/free/fedora/updates/45/aarch64/')
        self.assertEqual(ET.tostring(xml), ET.tostring(ET.parse(self.path).getroot()))

    def test_normal_metalink_after_stable_update_or_no_match(self):
        for version in ('26.3.3', '26.3.2'):
            def query(arch, args, names):
                if 'mesa-filesystem' in names:
                    return {'mesa-filesystem': version}
                self.assertEqual(version, '26.3.2')
                raise subprocess.TimeoutExpired('dnf', 90)
            selector['select'](self.path, 'x86_64', query)
            self.assertEqual(self.original, self.path.read_bytes())
