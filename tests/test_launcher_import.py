import io
import json
from pathlib import Path
import runpy
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
importer = runpy.run_path(ROOT / 'packages/launcher/import.py')['main'].__globals__


class TestLauncherImport(unittest.TestCase):
    sha = 'a' * 40

    def test_selects_exact_branch_and_validates_revision(self):
        branch = dict(name=importer['REF'], commit=dict(id=self.sha))
        with patch.dict(importer, get=lambda path: json.dumps(branch) if
                        path == '/repository/branches/master' else b'{}'):
            self.assertEqual(importer['latest'](), self.sha)
            invalid = [('name', 'main'), ('name', 'feature/heroic-parity'),
                       ('commit', {'id': self.sha + '\nother=bad'})]
            for key, value in invalid:
                with patch.dict(branch, {key: value}), self.assertRaises(ValueError):
                    importer['latest']()

    def test_schedule_keeps_existing_build_until_source_changes(self):
        for previous, changed, build in [(None, True, 123), ((120, 'b'*40, '1.0.0'), True, 123),
                                         ((120, self.sha, '1.0.0'), False, 120)]:
            with patch.dict(importer, latest=lambda: self.sha, published=lambda: previous), \
                    patch('sys.stdout', new=io.StringIO()) as out:
                importer['plan'](123, False)
                self.assertEqual(out.getvalue().splitlines()[:3],
                                 ['revision=' + self.sha, 'changed=' + str(changed).lower(), f'build={build}'])
        with patch.dict(importer, latest=lambda: self.sha, published=lambda: (124, self.sha, '1.0.0')):
            with self.assertRaises(ValueError):
                importer['plan'](123, False)
            with patch('sys.stdout', new=io.StringIO()) as out:
                importer['plan'](123, True)
                self.assertIn('changed=true', out.getvalue())

    def test_marker_rejects_malformed_or_extra_values(self):
        for marker in ['12 a 1.0.2\n', f'12 {self.sha} 1.0.0\nbad=true\n', '123\n']:
            with patch.dict(importer, urlopen=lambda *a, **k: io.BytesIO(marker.encode())), \
                    self.assertRaises(ValueError):
                importer['published']()

    def archive(self, extra=None):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w:gz') as archive:
            for name in ['Cargo.lock', 'tools/dev.py', 'packaging/rpm/build.py']:
                item = tarfile.TarInfo('launcher-abc/' + name)
                item.size = 3
                item.mode = 0o755
                archive.addfile(item, io.BytesIO(b'foo'))
            if extra:
                archive.addfile(extra)
        return data.getvalue()

    def test_fetch_pinned_archive_without_pipeline(self):
        def get(path, limit):
            self.assertEqual(path, '/repository/archive.tar.gz?sha=' + self.sha)
            return self.archive()
        with tempfile.TemporaryDirectory() as work, patch.dict(importer, get=get):
            dest = Path(work) / 'private'
            importer['fetch'](self.sha, dest)
            self.assertEqual((dest / 'tools/dev.py').read_bytes(), b'foo')
            self.assertEqual(dest.stat().st_mode & 0o777, 0o700)

    def test_rejects_archive_escape_links_and_multiple_roots(self):
        link = tarfile.TarInfo('launcher-abc/link')
        link.type = tarfile.SYMTYPE
        link.linkname = 'Cargo.lock'
        for extra in [tarfile.TarInfo('/absolute'), tarfile.TarInfo('launcher-abc/../bad'),
                      tarfile.TarInfo('second-root/bad'), link]:
            with tempfile.TemporaryDirectory() as work, patch.dict(importer, get=lambda *a: self.archive(extra)):
                with self.assertRaises(ValueError):
                    importer['fetch'](self.sha, Path(work) / 'private')
                self.assertFalse((Path(work) / 'bad').exists())

    def test_token_not_forwarded_to_archive_redirects(self):
        def open_request(request, timeout):
            self.assertEqual(request.get_header('Private-token'), 'example')
            self.assertFalse(request.headers)
            response = io.BytesIO(b'fixture')
            response.url = request.full_url
            return response
        with patch.dict('os.environ', GITLAB_LAUNCHER_TOKEN='example'), patch.dict(importer, urlopen=open_request):
            self.assertEqual(importer['get']('/repository/archive.tar.gz'), b'fixture')

    def test_failure_diagnostics_never_repeat_private_log_lines(self):
        diagnose = runpy.run_path(ROOT / 'packages/launcher/diagnose.py')
        message = diagnose['summary'](['+ cargo test --private', 'private text',
            '  File "/work/private.py", line 19', 'FAIL: private_test (private)',
            'ImportError: libprivate.so.5: cannot open shared object file'])
        self.assertIn('cargo test', message)
        self.assertIn('line 19', message)
        self.assertIn('ImportError', message)
        self.assertNotIn('private', message)

    def test_no_secret_no_request(self):
        with patch.dict('os.environ', clear=True), self.assertRaisesRegex(RuntimeError, 'GITLAB_LAUNCHER_TOKEN'):
            importer['get']('/repository/archive.tar.gz')

    def test_desktop_profiles_only_x86(self):
        profiles = ElementTree.parse(ROOT / 'teams/workstation.xml')
        entry, = profiles.findall(".//packages/package[@name='infinity-game-launcher-beta']")
        self.assertEqual(entry.attrib['arch'], 'x86_64')
        parent, = [group for group in profiles.findall('packages') if entry in group]
        self.assertEqual(set(parent.attrib['profiles'].split(',')), {'Infinity-GNOME-Live', 'Infinity-GNOME-Disk'})
