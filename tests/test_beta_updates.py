import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'packages/infinity-updater/root/usr/share/infinityos/updater'))
import beta
import pending


class Channels(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.system = self.root / 'system'
        self.repos = self.system / 'etc/yum.repos.d'
        self.repos.mkdir(parents=True)
        self.trigger = self.root / 'system-update'
        self.enterContext(patch.object(beta, 'REPO', self.repos / 'beta.repo'))
        self.enterContext(patch.object(beta, 'RESTORING', self.repos / 'beta.restoring'))
        self.enterContext(patch.object(beta, 'installed_version', return_value=('2.0', 45)))

    def test_enable_failure_and_pending(self):
        stable = self.repos / 'stable.repo'
        stable.write_text('stable')
        def stage():
            text = beta.REPO.read_text()
            self.assertIn('/45/releases/2.0/beta/$basearch/', text)
            self.assertIn('\ngpgcheck=1\nrepo_gpgcheck=1', text)
            raise RuntimeError('unavailable')
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            beta.change(True, stage, self.trigger)
        self.assertFalse(beta.REPO.exists())
        self.assertEqual(stable.read_text(), 'stable')
        self.trigger.symlink_to(self.root / 'anything')
        for enable in (True, False):
            with self.assertRaisesRegex(RuntimeError, 'pending'):
                beta.change(enable, stage, self.trigger)

    def test_unmanaged_and_empty(self):
        beta.REPO.symlink_to(self.root / 'foreign')
        with self.assertRaisesRegex(RuntimeError, 'unmanaged'):
            beta.change(False, Mock(), self.trigger)
        beta.REPO.unlink()
        stage = Mock()
        beta.change(True, stage, self.trigger)
        with patch.object(beta, 'installed', return_value=set()):
            beta.change(False, stage, self.trigger)
        self.assertFalse(beta.REPO.exists())
        stage.assert_called_once_with()

    def test_missing_restore_and_retry(self):
        beta.REPO.write_text(beta.configuration())
        with patch.object(beta, 'installed', return_value={'sample.noarch'}):
            with self.assertRaises(RuntimeError):
                beta.change(False, Mock(side_effect=RuntimeError()), self.trigger)
            self.assertTrue(beta.REPO.exists())
            beta.change(False, Mock(), self.trigger)
            with self.assertRaises(RuntimeError):
                beta.finish_restore()
            self.assertTrue(beta.RESTORING.exists())
            with self.assertRaises(RuntimeError):
                beta.change(True, Mock(), self.trigger)
            retry = Mock()
            beta.change(False, retry, self.trigger)
            retry.assert_called_once_with(restore={'sample.noarch'})
        with patch.object(beta, 'installed', return_value=set()):
            beta.finish_restore()
        self.assertFalse(beta.RESTORING.exists())

    def test_only_our_marked_builds_are_restored(self):
        rows = ('panel|x86_64|1.fc45.infinityos.702.beta.1|InfinityOS\n'
                'other|noarch|1.fc45.infinityos.702.beta.1|Other vendor\n'
                'stable|noarch|1.fc45.infinityos.702|InfinityOS\n')
        with patch.object(subprocess, 'check_output', return_value=rows):
            self.assertEqual(beta.installed(), {'panel.x86_64'})

    def test_invalid_transactions(self):
        row = dict(name='sample', arch='noarch', version='1-1', source='fedora')
        tx = {'rpms': [{'action': 'Downgrade', 'nevra': 'sample-1-1.noarch'}]}
        with self.assertRaisesRegex(RuntimeError, 'unrelated'):
            beta.validate_restore({'sample.noarch'}, {'rpms': tx['rpms'] + [
                {'action': 'Replaced', 'nevra': 'different-2-1.noarch'}]}, [row])
        for entries in ([], [dict(row, source='third-party')], [dict(row, version='1-1.infinityos.2.beta.1')]):
            with self.assertRaises(RuntimeError):
                beta.validate_restore({'sample.noarch'}, tx, entries)
        with self.assertRaises(RuntimeError):
            beta.validate_restore({'sample.noarch'}, {'rpms': [{'action': 'Remove'}]}, [row])

    def test_native_roundtrip(self):
        if os.geteuid() or not all(shutil.which(x) for x in ('rpmbuild', 'createrepo_c', 'dnf5')):
            if os.environ.get('INFINITY_NATIVE_DNF_REQUIRED'):
                self.fail('Missing native DNF fixture dependencies')
            self.skipTest('Needs Fedora in an isolated root namespace')
        stable = '1.fc45.infinityos.2'
        testing = stable + '.beta.1'
        def build(name, rel, vendor='InfinityOS'):
            spec = self.root / 'fixture.spec'
            spec.write_text(f"""Name: {name}
Version: 1
Release: {rel}
Vendor: {vendor}
Summary: Test
License: MIT
BuildArch: noarch
%description
Test channel solver.
%files
""")
            subprocess.run(['rpmbuild', '-bb', '--quiet', '--define', f'_topdir {self.root}', str(spec)], check=True)
            return self.root / f'RPMS/noarch/{name}-1-{rel}.noarch.rpm'

        db = self.system / 'usr/lib/sysimage/rpm'
        db.mkdir(parents=True)
        def install(files):
            subprocess.run(['rpm', '--dbpath', str(db), '--noplugins', '--justdb', '--nosignature',
                            '-U', '--oldpackage', *map(str, files)], check=True)
        upstream = build('wm', '1.fc45', 'Fedora Project')
        customized = build('panel', stable)
        normal = build('ordinary', stable)
        betas = [build(name, testing) for name in ('panel', 'wm')]
        install([upstream, build('panel', '1.fc45.infinityos.1'), build('ordinary', '1')])
        vendors = self.system / 'usr/share/dnf5/vendors.d'
        vendors.mkdir(parents=True)
        shutil.copy(ROOT / 'packages/infinityos-repos/root/usr/share/dnf5/vendors.d/40-infinityos.conf', vendors)
        for repo, files in [('infinityos', [customized, normal]), ('fedora', [upstream]),
                            ('updates', []), ('infinityos-beta', betas)]:
            folder = self.root / repo
            folder.mkdir()
            for file in files:
                shutil.copy(file, folder)
            subprocess.run(['createrepo_c', '--quiet', str(folder)], check=True)
            content = f'[{repo}]\nname={repo}\nbaseurl={folder.as_uri()}\ngpgcheck=0\n'
            if repo == 'infinityos-beta':
                self.enterContext(patch.object(beta, 'configuration', return_value=content))
            else:
                (self.repos / (repo + '.repo')).write_text(content)
        offline = self.system / 'usr/lib/sysimage/libdnf5/offline'
        run = subprocess.run
        def isolated(args, **kw):
            if args == ['dnf', '-y', 'offline', 'reboot']:
                self.trigger.symlink_to(offline)
                return subprocess.CompletedProcess(args, 0)
            if args[0] == 'rpm':
                return run(['rpm', '--dbpath', str(db), *args[1:]], **kw)
            self.assertEqual(args[0], 'dnf')
            return run(['dnf5', '--installroot', str(self.system), '--releasever=45', *args[1:]], **kw)
        self.enterContext(patch.object(pending, 'TRIGGER', self.trigger))
        self.enterContext(patch.object(pending, 'OFFLINE', offline))
        self.enterContext(patch.object(pending, 'RESULT_DIRECTORY', self.root))
        self.enterContext(patch.object(pending.rpm_policy, 'exclusions', return_value={}))
        with patch.object(subprocess, 'run', side_effect=isolated):
            beta.change(True, pending.stage, self.trigger)
            self.assertEqual({p['name']: p['source'] for p in pending.packages()},
                             {'wm': 'infinityos-beta', 'panel': 'infinityos-beta', 'ordinary': 'infinityos'})
            self.trigger.unlink()
        install([*betas, normal])
        with patch.object(subprocess, 'run', side_effect=isolated):
            beta.change(False, pending.stage, self.trigger)
            self.assertTrue(self.trigger.is_symlink())
            self.assertEqual({p['name']: p['source'] for p in pending.packages()},
                             {'wm': 'fedora', 'panel': 'infinityos'})
            with self.assertRaisesRegex(RuntimeError, 'stable'):
                pending.stage()
        install([upstream, customized])
        with patch.object(subprocess, 'run', side_effect=isolated):
            beta.finish_restore()
        self.assertFalse(beta.REPO.exists() or beta.RESTORING.exists())

        # After promotion the newer stable pair must both come from InfinityOS,
        # even when the previous stable compositor only existed in Fedora.
        self.trigger.unlink()
        install(betas)
        beta.REPO.write_text(beta.configuration())
        promoted = [build(name, '1.fc45.infinityos.3') for name in ('panel', 'wm')]
        for file in promoted:
            shutil.copy(file, self.root / 'infinityos')
        subprocess.run(['createrepo_c', '--quiet', str(self.root / 'infinityos')], check=True)
        with patch.object(subprocess, 'run', side_effect=isolated):
            beta.change(False, pending.stage, self.trigger)
            self.assertEqual({p['name']: p['source'] for p in pending.packages()},
                             {'wm': 'infinityos', 'panel': 'infinityos'})
            self.assertTrue(all(p['version'].endswith('.infinityos.3') for p in pending.packages()))
        install(promoted)
        with patch.object(subprocess, 'run', side_effect=isolated):
            beta.finish_restore()
        self.assertFalse(beta.REPO.exists() or beta.RESTORING.exists())


if __name__ == '__main__':
    unittest.main()
