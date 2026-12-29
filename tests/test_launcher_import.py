import io
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
importer = runpy.run_path(ROOT / 'packages/launcher/import.py')['main'].__globals__


class TestLauncherImport(unittest.TestCase):
    def setUp(self):
        self.pipeline = dict(ref=importer['REF'], id=123, sha='a' * 40, status='success', source='push')
        self.jobs = [dict(name=name, id=index, ref=importer['REF'], pipeline=dict(id=123),
                          status='success', commit=dict(id=self.pipeline['sha']))
                     for index, name in enumerate(importer['JOBS'], 1)]

    def api(self, path, limit=None):
        if path.startswith('/pipelines?'):
            self.assertIn('source=push', path)
            self.assertIn('ref=feature%2Fheroic-parity', path)
            return json.dumps([self.pipeline]).encode()
        return {
            '/pipelines/123': json.dumps(self.pipeline).encode(),
            '/pipelines/123/jobs?per_page=100': json.dumps(self.jobs).encode(),
            '/jobs/1/artifacts/rpm/launcher.rpm': b'launcher',
            '/jobs/2/artifacts/rpm/engine.rpm': b'engine',
        }[path]

    def test_schedule_detects_only_newer_builds(self):
        with patch.dict(importer, get=self.api), patch.object(sys, 'argv', ['import.py', 'check']):
            for published in (0, 122, 123, 124):
                with patch.dict(importer, published=lambda: published), patch('sys.stdout', new=io.StringIO()) as out:
                    if published > 123:
                        with self.assertRaisesRegex(ValueError, 'roll back'):
                            importer['main']()
                    else:
                        importer['main']()
                        self.assertEqual(out.getvalue().splitlines(),
                                         ['pipeline=123', 'changed=' + str(published < 123).lower()])

    def test_no_other_ref_or_source(self):
        for key, value in [('source', 'web'), ('ref', 'main'), ('status', 'failed'),
                           ('sha', 'unknown'), ('id', -1)]:
            with self.assertRaises(ValueError):
                importer['check_pipeline']({**self.pipeline, key: value})

    def test_consistent_artifact_pair(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(importer, get=self.api):
            folder = Path(work) / 'pair'
            importer['fetch'](123, folder)
            self.assertEqual((folder / 'revision').read_text().strip(), self.pipeline['sha'])
            for kind in ('launcher', 'engine'):
                self.assertEqual((folder / f'{kind}.rpm').read_bytes(), kind.encode())

    def test_rejects_mixed_jobs(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(importer, get=self.api):
            for key, value in [('ref', 'other'), ('pipeline', {'id': 42}), ('status', 'failed'),
                               ('commit', {'id': 'b' * 40})]:
                with patch.dict(self.jobs[1], {key: value}), self.assertRaises(ValueError):
                    importer['fetch'](123, Path(work) / key)
                self.assertFalse((Path(work) / key / 'revision').exists())

    def test_no_secret_no_request(self):
        with patch.dict('os.environ', clear=True), self.assertRaisesRegex(RuntimeError, 'GITLAB_LAUNCHER_TOKEN'):
            importer['get']('/pipelines')

    def test_desktop_profiles_only_x86(self):
        profiles = ElementTree.parse(ROOT / 'teams/workstation.xml')
        entry, = profiles.findall(".//packages/package[@name='infinity-game-launcher-beta']")
        self.assertEqual(entry.attrib['arch'], 'x86_64')
        parent, = [group for group in profiles.findall('packages') if entry in group]
        self.assertEqual(set(parent.attrib['profiles'].split(',')), {'Infinity-GNOME-Live', 'Infinity-GNOME-Disk'})
