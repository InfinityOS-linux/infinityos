"""Channel isolation when promoting the tested desktop into stable."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('desktop_route', ROOT / 'packages/hdr/route.py')
routing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(routing)


class PromotionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.stable, self.hdr, self.beta = [Path(temp.name, n) for n in ('stable', 'hdr', 'beta')]
        self.files = {}
        for folder, packages in [(self.stable, routing.COMPONENTS), (self.hdr, routing.EXPECTED)]:
            folder.mkdir()
            for key in packages:
                self.add(folder, key)

    def add(self, folder, key, release='2.fc45.infinityos.873'):
        path = folder / f'{key[0]}.{key[1]}.rpm'
        path.touch()
        self.files[path] = key, release, 'InfinityOS'
        return path

    def route(self, run=''):
        with patch.dict(os.environ, BETA_COMPONENT_RUN=run), \
                patch.object(routing, 'metadata', side_effect=self.files.__getitem__):
            routing.route(self.stable, self.hdr, self.beta, 'stable')

    def test_promoted_packages_leave_an_empty_overlay(self):
        self.route()
        self.assertEqual(list(self.beta.iterdir()), [])
        self.assertEqual(len(list(self.stable.glob('*.rpm'))),
                         len(routing.COMPONENTS | routing.EXPECTED))

    def test_stale_beta_artifact_fails_before_signing(self):
        self.beta.mkdir()
        self.add(self.beta, ('sushi', 'aarch64'), '1.fc45.infinityos.872.beta.1')
        with self.assertRaisesRegex(ValueError, 'Unpinned'):
            self.route()

    def test_stable_rejects_beta_suffix(self):
        self.add(self.stable, ('gamescope', 'x86_64'), '1.infinityos.fc45.infinityos.872.beta.1')
        with self.assertRaisesRegex(ValueError, 'leaked'):
            self.route()

    def test_future_preview_requires_the_full_set_and_stable_replacements(self):
        self.beta.mkdir()
        for key in routing.COMPONENTS:
            self.add(self.beta, key, '2.fc45.infinityos.874.beta.1')
        sushi = self.stable / 'sushi.aarch64.rpm'
        sushi.unlink()
        with self.assertRaisesRegex(ValueError, 'stable equivalent'):
            self.route('874')

        sushi.touch()
        (self.beta / 'gamescope.x86_64.rpm').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing beta components'):
            self.route('874')
        self.add(self.beta, ('gamescope', 'x86_64'), '2.infinityos.fc45.infinityos.874.beta.1')
        self.route('874')
