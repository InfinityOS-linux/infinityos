import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater'
sys.path.insert(0, str(SOURCE))
sys.path.insert(0, str(SOURCE.parents[5] / 'infinity-setup/root/usr/share/infinityos'))
import compatibility
import checker
import pending
import rpm_policy
import updater


def package(name, version='2-1', arch='x86_64'):
    return SimpleNamespace(get_name=lambda: name, get_evr=lambda: version, get_arch=lambda: arch)


def row(name, version='2-1', arch='x86_64', **extra):
    return dict(kind='RPM', name=name, version=version, arch=arch, source='test', **extra)


class CompatibilityTests(unittest.TestCase):
    def test_discovery_and_solver_receive_the_same_vendor_policy(self):
        policy = {'updates': ['nautilus.x86_64', 'nautilus-extensions.x86_64']}
        results = [SimpleNamespace(returncode=0, stdout=value, stderr='') for value in
                   ('nautilus|51.2-3.fc45.infinityos.678|infinityos|x86_64\n', '', '', '{"Devices": []}')]
        with patch.object(rpm_policy, 'exclusions', return_value=policy), \
             patch.object(checker, '_run', side_effect=results) as run, \
             patch.object(checker, 'classify_updates', side_effect=lambda rows, _: rows) as solve, \
             patch.object(checker, 'check_tools', return_value=([], [])), \
             patch.object(checker, 'check_github_updates', return_value=([], [])), \
             patch.object(checker, 'installed_version', return_value=('2.0', 45)), \
             patch.object(checker, 'load_manifest', return_value={'version': '2.0', 'fedora_release': 45}):
            state = checker.check_updates()
        self.assertIn('--setopt=updates.excludepkgs=nautilus.x86_64,nautilus-extensions.x86_64',
                      run.call_args_list[0].args[0])
        self.assertEqual(solve.call_args.args[1], policy)
        self.assertTrue(state['rpm_check_ok'])
        self.assertEqual([item['source'] for item in state['updates']], ['infinityos'])

    def test_only_exact_skipped_versions_and_architectures_are_deferred(self):
        transaction = SimpleNamespace(get_broken_dependency_packages=lambda: [package('held')],
                                      get_conflicting_packages=lambda: [package('conflict')])
        rows = [row('held'), row('held', arch='i686'), row('held', version='1.5-1'), row('ready'), row('conflict')]
        marked = compatibility.classify_transaction(rows, transaction)
        self.assertEqual([item['name'] for item in marked if item.get('deferred')], ['held', 'conflict'])
        self.assertNotIn('deferred', rows[0], 'input data must not be mutated')
        self.assertEqual(marked[-1]['deferred_reason'], 'conflict')

    def test_new_solver_result_clears_a_previous_hold(self):
        transaction = SimpleNamespace(get_broken_dependency_packages=lambda: [], get_conflicting_packages=lambda: [])
        result = compatibility.classify_transaction([row('held', deferred=True, deferred_reason='dependencies')], transaction)
        self.assertNotIn('deferred', result[0])
        self.assertEqual(updater.install_commands(result)[0][0], 'System packages')

    def test_held_packages_do_not_enable_an_install_or_remaining_update_warning(self):
        held = row('held', deferred=True)
        self.assertEqual(updater.install_commands([held]), [])
        self.assertEqual(updater.pending_rpm_names([held], [held]), [])
        ready = row('ready')
        self.assertEqual(len(updater.install_commands([held, ready])), 1)

    def test_a_downloaded_pending_version_takes_precedence_over_a_hold(self):
        held = row('held', deferred=True)
        offline = {'pending': True, 'packages': [row('held')]}
        result = updater.update_rows([held], offline)
        self.assertTrue(result[0]['pending'])
        self.assertFalse(result[0]['deferred'])

    def test_failed_solver_keeps_the_update_visible_and_reports_uncertainty(self):
        outputs = [SimpleNamespace(returncode=0, stdout='held|2-1|test|x86_64\n', stderr=''),
                   SimpleNamespace(returncode=0, stdout='', stderr=''),
                   SimpleNamespace(returncode=0, stdout='', stderr=''),
                   SimpleNamespace(returncode=0, stdout='{"Devices": []}', stderr='')]
        with patch.object(checker, '_run', side_effect=outputs), \
             patch.object(checker, 'classify_updates', side_effect=RuntimeError('metadata unavailable')), \
             patch.object(checker, 'check_tools', return_value=([], [])), \
             patch.object(checker, 'check_github_updates', return_value=([], [])), \
             patch.object(checker, 'installed_version', return_value=('1.0', 45)), \
             patch.object(checker, 'load_manifest', return_value={'version': '1.0', 'fedora_release': 45}):
            state = checker.check_updates()
        self.assertEqual(len(state['updates']), 1)
        self.assertNotIn('deferred', state['updates'][0])
        self.assertFalse(state['rpm_check_ok'])
        self.assertIn('metadata unavailable', ' '.join(state['errors']))


class NativeSolverTests(unittest.TestCase):
    @unittest.skipUnless(os.uname().machine == 'x86_64', 'Launcher Beta is x86_64 only')
    def test_gamehelper_upgrade_installs_launcher_once(self):
        if not (importlib.util.find_spec('libdnf5') and
                all(shutil.which(x) for x in ('rpmbuild', 'rpmspec', 'rpm', 'createrepo_c'))):
            if os.environ.get('INFINITY_NATIVE_DNF_REQUIRED'):
                self.fail('Missing Launcher Beta solver test dependencies')
            self.skipTest('Needs Fedora RPM tools and libdnf5')
        import libdnf5
        shell = 'infinityos-shell-extensions'
        app = 'infinity-game-launcher-beta'
        engine = 'infinity-game-launcher-godot'
        spec = Path(__file__).resolve().parents[1] / 'packages' / shell / f'{shell}.spec'
        recommendations = subprocess.check_output(['rpmspec', '-q', '--recommends', spec], text=True)
        self.assertIn(f'{app}(x86-64)', recommendations.splitlines())
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            repo = root / 'infinityos'
            repo.mkdir()
            system = root / 'system'
            db = system / 'usr/lib/sysimage/rpm'
            db.mkdir(parents=True)

            def build(name, release, deps=''):
                fixture = root / 'test.spec'
                arch = 'noarch' if name == shell else 'x86_64'
                fixture.write_text(f"""Name: {name}
Version: 1
Release: {release}
Vendor: InfinityOS
Summary: Launcher upgrade fixture
License: MIT
BuildArch: {arch}
{deps}
%description
Metadata only.
%files
""")
                subprocess.run(['rpmbuild', '-bb', '--quiet', '--define', f'_topdir {root}',
                                str(fixture)], check=True)
                return root / f'RPMS/{arch}/{name}-1-{release}.{arch}.rpm'

            def install(*files):
                subprocess.run(['rpm', '--dbpath', str(db), '--noplugins', '--justdb',
                                '--nosignature', '-U', *files], check=True)

            def solve(phase, weak=True):
                base = libdnf5.base.Base()
                config = base.get_config()
                config.installroot = str(system)
                config.plugins = False
                config.reposdir = []
                config.cachedir = str(root / f'cache-{phase}')
                config.system_state_dir = str(root / f'state-{phase}')
                config.best = False
                if not weak:
                    config.install_weak_deps = False
                base.get_vars().get().set('releasever', '45')
                base.setup()
                sack = base.get_repo_sack()
                sack.create_repo('infinityos').get_config().baseurl = [repo.as_uri()]
                sack.load_repos()
                tx = compatibility.resolve(base, libdnf5)
                return {item.get_package().get_name() for item in tx.get_transaction_packages()
                        if libdnf5.transaction.transaction_item_action_is_inbound(item.get_action())}

            install(build(shell, 1))
            recommend = f'Recommends: {app}(x86-64)'
            first = build(shell, 2, recommend)
            shutil.copy(first, repo)
            subprocess.run(['createrepo_c', '--quiet', repo], check=True)
            self.assertEqual(solve('unavailable'), {shell})
            runtime = build(engine, 1)
            for package in (runtime, build(app, 2, f'Requires: {engine} = 1-1')):
                shutil.copy(package, repo)
            subprocess.run(['createrepo_c', '--quiet', '--update', repo], check=True)
            self.assertEqual(solve('opt-out', weak=False), {shell})
            self.assertEqual(solve('first'), {shell, app, engine})
            # A user has removed Launcher Beta since the recommendation was introduced.
            install(first)
            shutil.copy(build(shell, 3, recommend), repo)
            subprocess.run(['createrepo_c', '--quiet', '--update', repo], check=True)
            self.assertEqual(solve('removed'), {shell})
            install(runtime, build(app, 1, f'Requires: {engine} = 1-1'))
            self.assertEqual(solve('update'), {shell, app})

    def test_release_sync_leaves_local_apps_and_unavailable_repos_alone(self):
        if not (os.geteuid() == 0 and all(shutil.which(x) for x in
                                         ('rpmbuild', 'rpm', 'createrepo_c', 'dnf5'))):
            self.skipTest('Needs disposable Fedora RPM environment')
        from importlib.machinery import SourceFileLoader
        loader = SourceFileLoader('release_helper', str(SOURCE.parents[2] / 'libexec/infinityos-upgrade-release'))
        helper = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(helper)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            system = root / 'system'
            repos = system / 'etc/yum.repos.d'
            repos.mkdir(parents=True)
            db = system / 'usr/lib/sysimage/rpm'
            db.mkdir(parents=True)

            def build(name, version, vendor=''):
                spec = root / 'package.spec'
                spec.write_text(f'Name: {name}\nVersion: {version}\nRelease: 1\n' +
                                (f'Vendor: {vendor}\n' if vendor else '') +
                                'Summary: Test\nLicense: MIT\nBuildArch: noarch\n%description\nTest\n%files\n')
                subprocess.run(['rpmbuild', '--quiet', '-bb', '--define', f'_topdir {root}', str(spec)], check=True)
                return root / f'RPMS/noarch/{name}-{version}-1.noarch.rpm'

            names = ('infinity-updater', 'infinityos-repos')
            installed = [build(name, 1, 'InfinityOS') for name in names] + [build('discord', 2), build('local-app', 1)]
            subprocess.run(['rpm', '--dbpath', str(db), '--noplugins', '--justdb', '-i',
                            '--nodeps', '--nosignature', *map(str, installed)], check=True)
            for repo, files in [('next', [build(n, 2, 'InfinityOS') for n in names]),
                                ('fedora', []), ('updates', []), ('rpmfusion', [build('discord', 1, 'RPM Fusion')])]:
                folder = root / repo
                folder.mkdir()
                for package in files:
                    shutil.copy(package, folder)
                subprocess.run(['createrepo_c', '--quiet', str(folder)], check=True)
                if repo != 'next':
                    (repos / f'{repo}.repo').write_text(f'[{repo}]\nname={repo}\nbaseurl={folder.as_uri()}\ngpgcheck=0\n')
            (repos / 'broken.repo').write_text('[broken]\nname=broken\nbaseurl=file:///does-not-exist/\nskip_if_unavailable=0\n')
            offline = system / 'usr/lib/sysimage/libdnf5/offline'
            def isolated(args, *, capture=False):
                if args[0] == 'rpm':
                    cmd = ['rpm', '--dbpath', str(db), *args[1:]]
                else:
                    # Only the disposable metadata-only fixtures are unsigned.
                    cmd = ['dnf5', '--installroot', str(system), '--releasever=45',
                           *(arg.replace('gpgcheck=1', 'gpgcheck=0') for arg in args[1:]
                             if not arg.startswith('--setopt=infinityos-next.gpgkey='))]
                return subprocess.run(cmd, check=True, text=True, stdout=subprocess.PIPE if capture else None)

            with patch.object(helper, 'run', side_effect=isolated), \
                 patch.object(helper, 'TRANSACTION', offline / 'transaction.json'), \
                 patch.object(rpm_policy, 'exclusions', return_value={}):
                helper.stage_release((root / 'next').as_uri())
            self.assertEqual({row['name'] for row in pending.packages(offline)}, set(names))

    def test_installed_infinityos_package_only_upgrades_from_its_own_repo(self):
        if not (importlib.util.find_spec('libdnf5') and
                all(shutil.which(name) for name in ('rpmbuild', 'rpm', 'createrepo_c', 'dnf5'))):
            self.skipTest('Requires Fedora RPM tools and libdnf5')
        import libdnf5
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            system = root / 'system'
            repos = system / 'etc/yum.repos.d'
            repos.mkdir(parents=True)
            spec = root / 'patched.spec'
            spec.write_text("""Name: infinity-test-patched
Version: %{fixture_version}
Release: 1
Vendor: %{fixture_vendor}
Summary: Disposable vendor policy fixture
License: MIT
BuildArch: noarch
%description
Metadata only.
%files
""")
            def build(version, vendor):
                subprocess.run(['rpmbuild', '-bb', '--quiet', '--define', f'_topdir {root}',
                                '--define', f'fixture_version {version}', '--define', f'fixture_vendor {vendor}',
                                str(spec)], check=True)
                return root / f'RPMS/noarch/infinity-test-patched-{version}-1.noarch.rpm'

            # Keep this test's RPM database, DNF cache and repositories separate
            # from the fixture which changes dependency metadata between solves.
            db = system / 'usr/lib/sysimage/rpm'
            db.mkdir(parents=True)
            subprocess.run(['rpm', '--dbpath', str(db), '--noplugins', '--justdb', '-i',
                            '--nodeps', '--nosignature', str(build(1, 'InfinityOS'))], check=True)
            for name, package in [('fixture', build(3, 'Fedora Project')), ('infinityos', build(2, 'InfinityOS'))]:
                folder = root / name
                folder.mkdir()
                shutil.copy2(package, folder)
                subprocess.run(['createrepo_c', '--quiet', str(folder)], check=True)
                (repos / f'{name}.repo').write_text(
                    f'[{name}]\nname={name}\nbaseurl={folder.as_uri()}\ngpgcheck=0\n')
            base = libdnf5.base.Base()
            base.get_config().installroot = str(system)
            base.get_config().plugins = False
            base.get_vars().get().set('releasever', '45')
            base.setup()
            policy = rpm_policy.system_exclusions(base, libdnf5)
            self.assertEqual(policy, {'fixture': ['infinity-test-patched.noarch']})
            def upgrades(*options):
                return subprocess.check_output([
                    'dnf5', '-q', '--installroot', str(system), '--releasever=45',
                    *rpm_policy.options(policy), *options, 'repoquery', '--upgrades', '--qf',
                    '%{repoid}|%{evr}\n', 'infinity-test-patched'], text=True).strip()
            self.assertEqual(upgrades(), 'infinityos|2-1')
            self.assertEqual(upgrades('--disable-repo=infinityos'), '')

    def test_real_solver_holds_and_releases_an_update_without_installing_anything(self):
        ready = (importlib.util.find_spec('libdnf5') is not None and
                 all(shutil.which(name) for name in ('rpmbuild', 'rpm', 'createrepo_c', 'dnf5')) and os.geteuid() == 0)
        if not ready:
            if os.environ.get('INFINITY_NATIVE_DNF_REQUIRED'):
                self.fail('Native libdnf5/RPM fixture dependencies are unavailable')
            self.skipTest('Native DNF fixture requires Fedora, libdnf5, RPM tools and root in a disposable container')
        import libdnf5
        import libdnf5.base
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            top, repo, system = (root / name for name in ('build', 'repo', 'system'))
            for path in (repo, system, top / 'SPECS'):
                path.mkdir(parents=True)
            def run(args):
                try:
                    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT)
                except subprocess.CalledProcessError as error:
                    self.fail(f'{args}:\n{error.output}')
            def build(name, version, requires=''):
                spec = top / 'SPECS' / f'{name}-{version}.spec'
                spec.write_text(f'''Name: {name}
Version: {version}
Release: 1
Summary: Disposable InfinityUpdater solver fixture
License: MIT
BuildArch: noarch
{requires}
%description
A metadata-only dependency solver test package.
%files
''')
                run(['rpmbuild', '--quiet', '--define', f'_topdir {top}', '-bb', str(spec)])
                return top / 'RPMS/noarch' / f'{name}-{version}-1.noarch.rpm'
            old = [build(name, '1') for name in ('infinity-test-ready', 'infinity-test-held')]
            for name, requires in (('infinity-test-ready', ''), ('infinity-test-held', 'Requires: infinity-test-dependency >= 2')):
                shutil.copy2(build(name, '2', requires), repo)
            run(['createrepo_c', '--quiet', str(repo)])
            run(['rpm', '--root', str(system), '--initdb'])
            run(['rpm', '--root', str(system), '-i', '--nodeps', '--nosignature', *map(str, old)])
            installed = run(['rpm', '--root', str(system), '-qa'])
            rows = [row(name, arch='noarch') for name in ('infinity-test-ready', 'infinity-test-held')]
            def inspect(phase):
                base = libdnf5.base.Base()
                config = base.get_config()
                config.installroot = str(system)
                config.plugins = False
                config.reposdir = []
                config.cachedir = str(root / f'cache-{phase}')
                config.system_state_dir = str(root / f'state-{phase}')
                config.best = False
                config.skip_unavailable = True
                base.get_vars().get().set('releasever', '45')
                base.setup()
                sack = base.get_repo_sack()
                source = sack.create_repo('fixture')
                source.get_config().baseurl = [repo.as_uri()]
                source.get_config().gpgcheck = False
                source.get_config().repo_gpgcheck = False
                sack.load_repos()
                return compatibility.classify_transaction(rows, compatibility.resolve(base, libdnf5))
            first = inspect('held')
            self.assertEqual([item['name'] for item in first if item.get('deferred')], ['infinity-test-held'])
            shutil.copy2(build('infinity-test-dependency', '2'), repo)
            run(['createrepo_c', '--quiet', '--update', str(repo)])
            second = inspect('ready')
            self.assertFalse(any(item.get('deferred') for item in second))
            # One hold matches an installed build, the other an available update.
            holds = [dict(name=name, version=version, arch='noarch', nevra=f'{name}-{version}.noarch')
                     for name, version in (('infinity-test-ready', '1-1'), ('infinity-test-held', '2-1'))]
            pending.write_result({'status': 'success', 'held_packages': holds}, root)
            offline = system / 'usr/lib/sysimage/libdnf5/offline'
            trigger = root / 'system-update'
            native_run = subprocess.run
            def fixture_dnf(command, **kwargs):
                if command == ['dnf', '-y', 'offline', 'reboot']:
                    trigger.symlink_to(offline)
                    return subprocess.CompletedProcess(command, 0)
                self.assertEqual(command[0], 'dnf')
                return native_run(['dnf5', '--installroot', str(system), '--releasever=45',
                                   '--setopt=reposdir=/nonexistent', '--repofrompath=fixture,' + repo.as_uri(),
                                   '--setopt=fixture.gpgcheck=0', '--setopt=fixture.repo_gpgcheck=0',
                                   *command[1:]], **kwargs)
            with patch.object(pending, 'OFFLINE', offline), patch.object(pending, 'TRIGGER', trigger), \
                 patch.object(pending, 'RESULT_DIRECTORY', root), patch.object(subprocess, 'run', side_effect=fixture_dnf):
                pending.stage()
            self.assertTrue(trigger.is_symlink())
            transaction = offline / 'transaction.json'
            batch = json.loads(transaction.read_text())['rpms']
            self.assertEqual([item['nevra'].replace('-0:', '-') for item in batch
                              if item['action'] == 'Upgrade'], ['infinity-test-ready-2-1.noarch'])
            self.assertEqual(run(['rpm', '--root', str(system), '-qa']), installed)


if __name__ == '__main__':
    unittest.main()
