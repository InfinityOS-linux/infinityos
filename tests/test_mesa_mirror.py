from pathlib import Path
import runpy
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
selector = runpy.run_path(str(ROOT / 'scripts/select-stable-mesa'))


class StableMesaTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)
        self.manifest = self.cache / 'workstation.xml'
        self.original = (ROOT / 'teams/workstation.xml').read_text()
        self.manifest.write_text(self.original)

    def test_iso_root_has_mesa_before_driver_selection(self):
        bootstrap = (ROOT / 'scripts/prepare-infinity-bootstrap').read_text()
        self.assertIn('mesa-filesystem', next(line for line in bootstrap.splitlines()
                                              if 'install dnf5 filesystem' in line).split())
        wrapper = (ROOT / 'kiwi-build').read_text()
        self.assertLess(wrapper.index('scripts/prepare-infinity-bootstrap'), wrapper.index('scripts/select-stable-mesa'))

    def test_only_verified_drivers_leave_the_kiwi_transaction(self):
        for arch in selector['DRIVERS']:
            self.manifest.write_text(self.original)
            prepare = selector['prepare']
            with patch.dict(prepare.__globals__, fetch=lambda *_: ['va.rpm', 'vulkan.rpm']), \
                 patch.object(sp, 'check_output', return_value='26.3.2'), patch.object(sp, 'run') as command:
                prepare('/build', self.cache, arch, self.manifest)
            self.assertIn('--setopt=localpkg_gpgcheck=1', command.call_args_list[1].args[0])
            self.assertEqual(len(command.call_args_list), 4)
            self.assertNotIn('-drivers-freeworld', self.manifest.read_text())
            self.assertIn('mesa-dri-drivers', self.manifest.read_text())

    def test_after_fedora_update_use_normal_signed_repositories(self):
        with patch.object(sp, 'check_output', return_value='26.3.3'), patch.object(sp, 'run') as command:
            selector['prepare']('/build', self.cache, 'aarch64', self.manifest)
            command.assert_not_called()
        self.assertEqual(self.original, self.manifest.read_text())

    def test_bad_cache_or_mirror_is_rejected(self):
        path = self.cache / 'mesa-va-drivers-freeworld-26.3.2-1.fc45.x86_64.rpm'
        path.write_bytes(b'wrong')
        with patch.object(sp, 'run') as command, self.assertRaises(RuntimeError):
            command.return_value.returncode = 0
            list(selector['fetch'](self.cache, 'x86_64'))
        self.assertEqual(self.original, self.manifest.read_text())
