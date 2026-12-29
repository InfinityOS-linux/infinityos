import importlib.util
import ast
import hashlib
import json
import os
import subprocess
from importlib.machinery import SourceFileLoader
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from unittest.mock import patch
from urllib.error import HTTPError


SOURCE = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater'
sys.path.insert(0, str(SOURCE))
sys.path.insert(0, str(SOURCE.parents[5] / 'infinity-setup/root/usr/share/infinityos'))


def load(name):
    spec = importlib.util.spec_from_file_location(name, SOURCE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load('checker')
i18n = load('i18n')
updater = load('updater')
progress = load('progress')
release = load('release')
github_update = load('github_update')

helper_path = SOURCE.parents[2] / 'libexec/infinityos-upgrade-release'
spec = importlib.util.spec_from_loader('upgrade_release', SourceFileLoader('upgrade_release', str(helper_path)))
upgrade_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upgrade_release)


class UpdaterTests(unittest.TestCase):
    def test_release_prerequisites_match_system_updates_only(self):
        state = dict(release={'supported': True}, rpm_check_ok=True)
        with patch.object(updater, 'tr', side_effect=lambda text: text):
            check = updater.release_blocker
            self.assertIsNone(check(state, [{'kind': 'Flatpak user'}, {'kind': 'InfinityApps CLI'}], False, False))
            for source in ('rpmfusion-nonfree', 'google-chrome', 'updates'):
                app = dict(kind='RPM', name='discord', source=source)
                self.assertIsNone(check(state, [app, dict(app, deferred=True)], False, False))
            self.assertIsNone(check(dict(state, rpm_check_ok=False), [], False, False))
            updater_rpm = dict(kind='RPM', name='infinity-updater', source='infinityos')
            self.assertIn('Update InfinityUpdater', check(state, [updater_rpm], False, False))
            self.assertIn('Beta Updates', check(state, [], True, False))
            self.assertIn('Restart', check(state, [], False, True))
            self.assertIn('Fedora base', check({'release': {'supported': False}}, [], False, False))

    def test_release_preflight_displays_newly_arrived_rpms_without_invoking_pkexec(self):
        release = {'version': '2.1', 'fedora_release': 45, 'supported': True}
        state = dict(release=release, rpm_check_ok=True,
                     updates=[dict(kind='RPM', name='infinity-updater', source='infinityos', version='1', arch='noarch')])
        app = Mock(state={'release': release, 'updates': []}, busy=False)
        node = next(n for n in ast.walk(ast.parse((SOURCE / 'updater.py').read_text()))
                    if isinstance(n, ast.FunctionDef) and n.name == 'on_release')
        env = dict(vars(updater), check_updates=lambda: state, save_state=Mock(),
                   offline_status=lambda: {}, run_update_command=Mock(),
                   beta=SimpleNamespace(REPO=Path('/nonexistent/beta'), RESTORING=Path('/nonexistent/restoring')),
                   threading=SimpleNamespace(Thread=lambda target, daemon: SimpleNamespace(start=target)),
                   GLib=SimpleNamespace(timeout_add=Mock(), idle_add=lambda cb, *args: cb(*args)))
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'on_release', 'exec'), env)
        env['on_release'](app, None)
        env['run_update_command'].assert_not_called()
        env['save_state'].assert_called_once_with(state)
        app.finish_refresh.assert_called_once()
        self.assertEqual(app.finish_refresh.call_args.args[0], state)
        self.assertTrue(app.finish_refresh.call_args.args[1])
        app.finish_error.assert_not_called()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        lock = patch.object(upgrade_release, "LOCK", Path(directory.name) / "update.lock")
        lock.start()
        self.addCleanup(lock.stop)
        self.enterContext(patch.object(upgrade_release, 'TRANSACTION', self.home / 'transaction.json'))
        self.enterContext(patch.object(upgrade_release, 'TRIGGER', self.home / 'system-update'))
        self.enterContext(patch('beta.installed', return_value=set()))
        self.enterContext(patch('beta.REPO', self.home / 'beta.repo'))
        self.enterContext(patch('beta.RESTORING', self.home / 'beta.restoring'))
        current = patch.object(checker, 'installed_version', return_value=('1.0', 44))
        latest = patch.object(checker, 'load_manifest', return_value={
            'version': '1.0', 'fedora_release': 44})
        current.start()
        latest.start()
        self.addCleanup(current.stop)
        self.addCleanup(latest.stop)
        github = patch.object(checker, 'check_github_updates', return_value=([], []))
        github.start()
        self.enterContext(patch.object(checker, 'check_tools', return_value=([], [])))
        self.addCleanup(github.stop)

    def test_check_reports_source_before_running_it(self):
        sources = []
        def run(args):
            expected = {'dnf': 'System packages', 'fwupdmgr': 'Device firmware'}
            if args[0] == 'flatpak':
                expected['flatpak'] = 'System Flatpaks' if '--system' in args else 'Your Flatpaks'
            self.assertEqual(sources[-1], expected[args[0]])
            return SimpleNamespace(returncode=0, stdout='{"Devices": []}', stderr='')
        with patch.object(checker, '_run', side_effect=run):
            checker.check_updates(sources.append)
        self.assertEqual(sources, ['System packages', 'InfinityApps apps',
            'System Flatpaks', 'Your Flatpaks', 'Device firmware', 'Infinity OS releases'])
        with patch.object(i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            self.assertEqual(i18n.tr('Checking: {source}').format(
                source=i18n.tr('System packages')), 'Sprawdzanie: Pakiety systemowe')

    def test_checks_each_source_and_saves_state(self):
        outputs = [
            type('Result', (), {'returncode': 0, 'stdout': 'firefox|158.0|updates\n', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': 'app/org.gnome.Evince/x86_64/stable\t51.0\tflathub\n', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '{"Devices": []}', 'stderr': ''})(),
        ]
        with patch.object(checker, '_run', side_effect=outputs), patch.object(
                checker.flatpak_updates, 'plan', return_value=[('app/org.gnome.Evince/x86_64/stable', 'abc')]):
            state = checker.check_updates()
        self.assertEqual([item['kind'] for item in state['updates']], ['RPM', 'Flatpak system'])
        self.assertEqual(state['updates'][0]['name'], 'firefox')
        self.assertEqual(state['errors'], [])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'updates.json'
            checker.save_state(state, path)
            self.assertEqual(checker.read_state(path), state)

    def test_launcher_beta_updates_as_an_ordinary_system_package(self):
        updates = [{'kind': 'RPM', 'name': f'infinity-game-launcher-{part}',
                    'version': '1.infinityos.125', 'source': 'infinityos'}
                   for part in ('beta', 'godot')]
        self.assertFalse(updater.includes_extension_update(updates))
        self.assertEqual(updater.install_commands(updates), [
            ('System packages', ['pkexec', '/usr/libexec/infinityos-upgrade-system'])])

    def test_extension_rpms_use_system_updates_and_require_session_restart(self):
        for package in ('infinityos-shell-extensions', 'infinity-terminal', 'infinity-updater'):
            updates = [{'kind': 'RPM', 'name': package, 'version': '1', 'source': 'infinityos'}]
            self.assertTrue(updater.includes_extension_update(updates))
            self.assertEqual(updater.install_commands(updates), [
                ('System packages', ['pkexec', '/usr/libexec/infinityos-upgrade-system'])])
        self.assertFalse(updater.includes_extension_update([
            {'kind': 'Flatpak user', 'name': 'infinity-terminal'}]))
        with patch.object(i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            self.assertEqual(i18n.tr('Sign out and back in to use updated extensions.'),
                             'Wyloguj się i zaloguj ponownie, aby korzystać ze zaktualizowanych rozszerzeń.')

    def test_network_monitor_distinguishes_offline_from_unknown(self):
        connectivity = SimpleNamespace(LOCAL=1, LIMITED=2, PORTAL=3, FULL=4, UNKNOWN=0)
        gio = SimpleNamespace(NetworkConnectivity=connectivity)
        monitor = SimpleNamespace(get_network_available=lambda: False,
                                  get_connectivity=lambda: connectivity.UNKNOWN)
        self.assertTrue(updater.network_is_offline(monitor, gio))
        monitor.get_network_available = lambda: True
        for status in (connectivity.LOCAL, connectivity.LIMITED, connectivity.PORTAL):
            monitor.get_connectivity = lambda status=status: status
            self.assertTrue(updater.network_is_offline(monitor, gio))
        for status in (connectivity.FULL, connectivity.UNKNOWN):
            monitor.get_connectivity = lambda status=status: status
            self.assertFalse(updater.network_is_offline(monitor, gio))

    def test_updater_offline_copy_follows_system_language(self):
        with patch.object(i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            self.assertEqual(i18n.tr('No internet connection'), 'Brak połączenia z internetem')
            self.assertEqual(i18n.tr('Connect to the internet and check again.'),
                             'Połącz się z internetem i sprawdź ponownie.')
            self.assertEqual(i18n.update_count(1), '1 dostępna aktualizacja')
            self.assertEqual(i18n.update_count(3), '3 dostępne aktualizacje')
            self.assertEqual(i18n.update_count(12), '12 dostępnych aktualizacji')
            self.assertEqual(i18n.tr('RPM updates waiting for compatible dependencies: {packages}').format(
                packages='libheif'), 'Aktualizacje RPM czekają na zgodne zależności: libheif')
        with patch.object(i18n.locale, 'getlocale', return_value=('en_US', 'UTF-8')):
            self.assertEqual(i18n.tr('No internet connection'), 'No internet connection')
            self.assertEqual(i18n.update_count(1), '1 available update')

    def test_rpm_check_avoids_system_state_and_accepts_configured_repo_key(self):
        calls = []

        def run(args):
            calls.append(args)
            if args[0] == 'dnf':
                if not any(arg.startswith('--setopt=system_state_dir=') for arg in args):
                    return type('Result', (), {'returncode': 1, 'stdout': '',
                                               'stderr': 'Could not open packages.toml'})()
                if '--assumeyes' not in args:
                    return type('Result', (), {'returncode': 1, 'stdout': '',
                                               'stderr': 'Signing key not found'})()
            if args[0] == 'fwupdmgr':
                return type('Result', (), {'returncode': 0, 'stdout': '{"Devices": []}',
                                           'stderr': ''})()
            return type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()

        with patch.object(checker, '_run', side_effect=run):
            state = checker.check_updates()

        self.assertEqual(state['errors'], [])
        self.assertTrue(any(arg.startswith('--setopt=system_state_dir=') for arg in calls[0]))
        self.assertTrue(any(arg.startswith('--setopt=system_cachedir=') for arg in calls[0]))
        self.assertIn('--assumeyes', calls[0])

    def test_signed_new_release_is_separate_from_ordinary_updates(self):
        outputs = [
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '{"Devices": []}', 'stderr': ''})(),
        ]
        with patch.object(checker, '_run', side_effect=outputs), patch.object(
                checker, 'load_manifest', return_value={'version': '1.1', 'fedora_release': 44}):
            state = checker.check_updates()
        self.assertEqual(state['updates'], [])
        self.assertEqual(state['release'], {'version': '1.1', 'fedora_release': 44, 'supported': True})
        self.assertTrue(state['rpm_check_ok'])

    def test_release_validation_rejects_untrusted_paths_and_base_changes(self):
        self.assertIsNone(release.available_release({'version': '1.0', 'fedora_release': 44}, '1.0', 44))
        self.assertFalse(release.available_release({'version': '1.1', 'fedora_release': 45},
                                                   '1.0', 44)['supported'])
        with self.assertRaises(ValueError):
            release.repository_url('../1.1', 44, 'x86_64')
        with self.assertRaises(ValueError):
            release.repository_url('1.1', 44, 'i686')

    def test_release_helper_requires_current_packages_and_signed_target(self):
        with patch.object(upgrade_release.os, 'geteuid', return_value=0), patch.object(
                upgrade_release, 'installed_version', return_value=('1.0', 44)), patch.object(
                upgrade_release, 'load_manifest', return_value={'version': '1.1', 'fedora_release': 44}), patch.object(
                upgrade_release, 'run') as run, patch.object(
                upgrade_release.Path, 'is_file', return_value=True):
            run.side_effect = [type('R', (), {'stdout': 'btrfs\n'})(),
                               type('R', (), {'stdout': ''})(),
                               type('R', (), {'stdout': 'infinity-updater\n'})()]
            with self.assertRaisesRegex(ValueError, 'current InfinityUpdater package'):
                upgrade_release.main(['upgrader', '1.1', '44'])
            self.assertEqual([call.args[0][0] for call in run.call_args_list],
                             ['findmnt', 'mountpoint', 'dnf'])

        with patch.object(upgrade_release.os, 'geteuid', return_value=0), patch.object(
                upgrade_release, 'installed_version', return_value=('1.0', 44)), patch.object(
                upgrade_release, 'load_manifest', return_value={'version': '1.2', 'fedora_release': 44}), patch.object(
                upgrade_release, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'signed release'):
                upgrade_release.main(['upgrader', '1.1', '44'])
            run.assert_not_called()

    def test_release_helper_rejects_incomplete_backup_initialization_before_dnf(self):
        with patch.object(upgrade_release.os, 'geteuid', return_value=0), patch.object(
                upgrade_release, 'installed_version', return_value=('1.0', 44)), patch.object(
                upgrade_release, 'load_manifest', return_value={'version': '1.1', 'fedora_release': 44}), patch.object(
                upgrade_release.Path, 'is_file', lambda path: str(path) == '/etc/snapper/configs/root'), patch.object(
                upgrade_release, 'run', return_value=SimpleNamespace(stdout='btrfs\n')) as run:
            with self.assertRaisesRegex(ValueError, 'backup initialization is incomplete'):
                upgrade_release.main(['upgrader', '1.1', '44'])
            self.assertEqual([call.args[0][0] for call in run.call_args_list], ['findmnt'])

    def test_release_helper_downloads_before_install_and_marks_success_last(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            transaction = root / 'transaction.json'
            transaction.write_text('old transaction')
            os_release = root / 'os-release'
            os_release.write_text('NAME="Infinity OS"\nPRETTY_NAME="Infinity OS 45"\n'
                                  'ID=infinityos\nVERSION_ID=45\n')
            channel = 'infinity-updater.noarch\ninfinityos-repos.noarch\n'
            outputs = ['btrfs\n', '', '', 'x86_64\n', channel + 'optional.noarch\n',
                       channel + 'discord.x86_64\ncustom.i686\n', '', '']
            payload = json.dumps({'rpms': [{'action': 'Upgrade', 'repo_id': 'infinityos-next',
                                            'nevra': 'infinityos-repos-1.0-2.noarch'}]})
            events = []

            def run(args, **_kwargs):
                events.append(('run', args))
                if 'distro-sync' in args:
                    self.assertFalse(transaction.exists())
                    transaction.write_text(payload)
                return type('R', (), {'stdout': outputs.pop(0)})()

            def write(path, content):
                events.append(('write', path.name))
                if path.parent == root:
                    path.write_text(content)

            with patch.object(upgrade_release.os, 'geteuid', return_value=0), patch.object(
                    upgrade_release, 'installed_version', return_value=('2.0', 45)), patch.object(
                    upgrade_release, 'load_manifest', return_value={'version': '2.1', 'fedora_release': 45}), patch.object(
                    upgrade_release, 'run', side_effect=run), patch.object(
                    upgrade_release, 'write_atomic', side_effect=write), patch.object(
                    upgrade_release.Path, 'is_file', return_value=True), patch.object(
                    upgrade_release, 'REPO_FILE', root / 'infinityos.repo'), patch.object(
                    upgrade_release, 'MARKER', root / 'infinityos-release'), patch.object(
                    upgrade_release, 'OS_RELEASE', os_release), patch.object(
                    upgrade_release, 'PENDING', root / 'pending.json'), patch.object(
                    upgrade_release, 'TRANSACTION', transaction), patch.object(
                    upgrade_release, 'read_result', return_value={'status': 'failed', 'release': True,
                    'phase': 'clock', 'transaction': hashlib.sha256(payload.encode()).hexdigest()}):
                upgrade_release.main(['upgrader', '2.1', '45'])
                self.assertFalse((root / 'infinityos-release').exists())
                digest = hashlib.sha256(transaction.read_bytes()).hexdigest()
                with patch.object(upgrade_release.Path, 'read_text', side_effect=[
                        (root / 'pending.json').read_text(), digest, os_release.read_text()]):
                    upgrade_release.finish()

            commands = [args for kind, args in events if kind == 'run']
            self.assertIn('--repo=infinityos', commands[2])
            self.assertEqual(commands[2][-1], 'infinity-updater')
            sync = commands[6]
            self.assertEqual(sync[sync.index('distro-sync'):], ['distro-sync', '--offline', '--',
                              'infinity-updater.noarch', 'infinityos-repos.noarch'])
            self.assertEqual([opt for opt in sync if opt.startswith('--repo=')],
                             ['--repo=infinityos-next', '--repo=fedora', '--repo=updates'])
            self.assertIn('--setopt=infinityos-next.repo_gpgcheck=1', sync)
            self.assertIn('--setopt=infinityos-next.gpgcheck=1', sync)
            self.assertFalse({'--skip-broken', '--allowerasing', '--allow-vendor-change'} & set(sync))
            self.assertEqual(commands[7][-2:], ['offline', 'reboot'])
            self.assertEqual(events[-1], ('write', 'infinityos-release'))
            self.assertEqual((root / 'infinityos-release').read_text(), '2.1\n')
            self.assertIn('INFINITYOS_VERSION_ID=2.1', os_release.read_text())
            self.assertIn('PRETTY_NAME="InfinityOS _02.1 (Fedora 45)"', os_release.read_text())

    def test_release_cannot_arm_erase_foreign_or_dependency_only_transactions(self):
        target = {'infinity-updater.noarch'}
        valid = dict(action='Upgrade', repo_id='infinityos-next', nevra='infinity-updater-1-2.noarch')
        dep = dict(action='Install', repo_id='updates', nevra='libexample-1-2.x86_64')
        upgrade_release.validate_release({'rpms': [valid, dep]}, target)
        for items in ([dep], [dict(valid, repo_id='fedora')], [valid, dict(dep, repo_id='other')],
                      [valid, dict(dep, action='Remove')], []):
            with self.subTest(items=items), self.assertRaises(ValueError):
                upgrade_release.validate_release({'rpms': items}, target)

    def test_incomplete_release_never_runs_unrestricted_sync(self):
        with patch.object(upgrade_release, 'run', return_value=SimpleNamespace(stdout='discord.x86_64')) as run:
            with self.assertRaisesRegex(ValueError, 'Missing release packages'):
                upgrade_release.stage_release('file:///test')
            self.assertFalse(any('distro-sync' in call.args[0] for call in run.call_args_list))

    def test_release_helper_never_marks_a_failed_package_transaction(self):
        from subprocess import CalledProcessError
        channel = 'infinity-updater.noarch\ninfinityos-repos.noarch\n'
        outputs = ['btrfs\n', '', '', 'aarch64\n', channel, channel]

        def run(args, **_kwargs):
            if 'distro-sync' in args:
                raise CalledProcessError(1, args)
            return type('R', (), {'stdout': outputs.pop(0)})()

        with patch.object(upgrade_release.os, 'geteuid', return_value=0), patch.object(
                upgrade_release, 'installed_version', return_value=('1.0', 44)), patch.object(
                upgrade_release, 'load_manifest', return_value={'version': '1.1', 'fedora_release': 44}), patch.object(
                upgrade_release, 'run', side_effect=run), patch.object(
                upgrade_release, 'write_atomic') as write, patch.object(
                upgrade_release.Path, 'is_file', return_value=True):
            with self.assertRaises(CalledProcessError):
                upgrade_release.main(['upgrader', '1.1', '44'])
            write.assert_not_called()

    def test_installation_only_runs_for_sources_with_updates(self):
        commands = updater.install_commands([{'kind': 'RPM'}, {'kind': 'Flatpak user', 'ref': 'app/org.test.App/aarch64/stable'},
                                             {'kind': 'Firmware'}])
        self.assertEqual(commands[0][1], ['pkexec', '/usr/libexec/infinityos-upgrade-system'])
        self.assertEqual(commands[1][1][:3], ['flatpak', 'update', '--user'])
        self.assertEqual(commands[2][1], ['pkexec', '/usr/bin/fwupdmgr', 'update', '--assume-yes',
                                          '--no-reboot-check'])
        self.assertEqual(len(commands), 3)

    def test_pending_rpm_updates_are_not_reported_as_installed(self):
        before = [{'kind': 'RPM', 'name': 'libheif'},
                  {'kind': 'RPM', 'name': 'libheif-ffmpeg'},
                  {'kind': 'Flatpak user', 'name': 'org.example.App'}]
        after = [{'kind': 'RPM', 'name': 'libheif-ffmpeg'},
                 {'kind': 'Flatpak user', 'name': 'org.example.App'}]
        self.assertEqual(updater.pending_rpm_names(before, after), ['libheif-ffmpeg'])
        self.assertEqual(updater.pending_rpm_names(before, []), [])

    def test_droidloom_offers_one_owner_only_update_and_rechecks_installed_versions(self):
        app = next(app for app in github_update.APPS if app.kind == 'droidloom')
        android = github_update.android
        state = dict(architecture=os.uname().machine, runtime_version='0.1.0-63',
                     image_version='0.1.0-63', base_version='0.1.0-62', fallback_sha256='old')
        spec = {'host_uid': os.getuid() + 1}
        packages = {'droidloom-runtime': {'version': '0.1.0-66'}, 'droidloom-image': {'version': '0.1.0-66'},
                    'droidloom-base': {'version': '0.1.0-65'}}
        self.enterContext(patch.object(github_update, 'APPS', [app]))
        self.enterContext(patch.object(github_update, '_installed', return_value={}))
        self.enterContext(patch.object(github_update, 'available', return_value=True))
        self.enterContext(patch.object(github_update, 'installed', return_value=True))
        self.enterContext(patch.object(android, 'configured_addon', return_value=None))
        self.enterContext(patch.object(android, 'read_json', side_effect={android.READY: state,
                                                                       android.CELL_SPEC: spec}.get))
        fetch = self.enterContext(patch.object(android, 'resolve_packages', return_value=packages))
        self.assertEqual(github_update.check_github_updates(self.home), ([], []))
        fetch.assert_not_called()
        spec['host_uid'] = os.getuid()
        updates, errors = github_update.check_github_updates(self.home)
        self.assertFalse(errors)
        self.assertEqual(updates, [{'kind': 'InfinityApps Android', 'name': 'Droidloom',
                                    'version': '0.1.0-66', 'source': app.source}])
        self.assertEqual(updater.install_commands(updates), [
            ('Droidloom', ['pkexec', '/usr/bin/python3', android.HELPER, '--update'])])
        state.update(runtime_version='0.1.0-66', image_version='0.1.0-66', base_version='0.1.0-65')
        self.assertEqual(github_update.check_github_updates(self.home), ([], []))
        fetch.assert_called_once()

    def test_installed_setup_rpm_appears_and_uses_verified_update_path(self):
        app = next(app for app in github_update.APPS if app.name == 'PhotoCraft')
        with patch.object(github_update, '_installed', return_value={'photocraft': ('0.17.0', '1')}), \
             patch.object(github_update, 'latest_rpm_asset', return_value=({'tag_name': 'v0.18.0'}, {})), \
             patch.object(github_update, '_newer', return_value=True):
            updates, errors = github_update.check_github_updates(self.home)
        self.assertEqual(errors, [])
        self.assertEqual(updates, [{'kind': 'InfinityApps RPM', 'name': 'PhotoCraft',
                                    'version': 'v0.18.0', 'source': app.source}])
        self.assertEqual(updater.install_commands(updates), [
            ('PhotoCraft', ['python3', '/usr/share/infinityos/updater/github_update.py',
                            app.source])])

    def test_new_craft_rpms_are_tracked_by_infinity_updater(self):
        installed = {name: ('0.1.0', '1') for name in
                     ('craft-anything', 'materialcraft', 'solidcraft', 'texturecraft')}
        with patch.object(github_update, '_installed', return_value=installed), \
             patch.object(github_update, 'latest_rpm_asset',
                          return_value=({'tag_name': 'v0.2.0'}, {})), \
             patch.object(github_update, '_newer', return_value=True):
            updates, errors = github_update.check_github_updates(self.home)
        self.assertEqual(errors, [])
        self.assertEqual({item['name'] for item in updates},
                         {'Craft Anything', 'MaterialCraft', 'SolidCraft', 'TextureCraft'})
        self.assertEqual(len(updater.install_commands(updates)), 4)

    def test_setup_rpm_version_comparison_uses_rpm_ordering(self):
        rpm = SimpleNamespace(labelCompare=Mock(return_value=1))
        with patch.dict(sys.modules, {'rpm': rpm}):
            self.assertTrue(github_update._newer('v0.18.0', ('0.17.0', '1')))
            with self.assertRaisesRegex(ValueError, 'Unrecognized release version'):
                github_update._newer('release-latest', ('0.17.0', '1'))
        rpm.labelCompare.assert_called_once_with(('0', '0.18.0', '0'),
                                                  ('0', '0.17.0', '1'))

    def test_github_rate_limit_stops_requests_across_refreshes_until_reset(self):
        limited = HTTPError('https://api.github.com/', 403, 'rate limit exceeded', {
            'X-RateLimit-Remaining': '0',
            'X-RateLimit-Reset': '10360',
        }, None)
        with patch.object(github_update, '_installed', return_value={
            'photocraft': ('0.17.0', '1'), 'lightcraft': ('0.17.0', '1'),
        }), patch.object(github_update, 'latest_rpm_asset', side_effect=[
            limited, ({'tag_name': 'v0.18.0'}, {}), ({'tag_name': 'v0.18.0'}, {}),
        ]) as fetch, patch.object(github_update.time, 'time', return_value=10000) as now, \
                patch.object(github_update, '_newer', return_value=True):
            self.assertEqual(github_update.check_github_updates(self.home), ([], []))
            now.return_value = 10100
            self.assertEqual(github_update.check_github_updates(self.home), ([], []))
            fetch.assert_called_once()
            now.return_value = 10361
            updates, errors = github_update.check_github_updates(self.home)
            self.assertEqual({row['name'] for row in updates}, {'PhotoCraft', 'LightCraft'})
            self.assertEqual(errors, [])
            self.assertEqual(github_update.check_github_updates(self.home), (updates, []))
            self.assertEqual(fetch.call_count, 3)

    def test_github_access_errors_without_rate_limit_remain_visible(self):
        forbidden = HTTPError('https://api.github.com/', 403, 'forbidden', {}, None)
        with patch.object(github_update, '_installed', return_value={'photocraft': ('0.17.0', '1')}), \
                patch.object(github_update, 'latest_rpm_asset', side_effect=forbidden) as fetch:
            _, errors = github_update.check_github_updates(self.home)
            self.assertEqual(len(errors), 1)
            self.assertIn('PhotoCraft', errors[0])
            fetch.assert_called_once()

    def test_setup_rpm_update_rejects_wrong_downloaded_package(self):
        def download(_app, _arch, directory):
            path = Path(directory) / 'photocraft.rpm'
            path.write_bytes(b'rpm')
            return path

        with patch.object(github_update, '_installed', return_value={'photocraft': ('0.17.0', '1')}), \
             patch.object(github_update, '_latest_rpm', side_effect=download), \
             patch.object(github_update.subprocess, 'run', return_value=SimpleNamespace(
                 stdout='different|0.18.0|1|aarch64')) as run, \
             patch.object(github_update.os, 'uname', return_value=SimpleNamespace(machine='aarch64')):
            with self.assertRaisesRegex(ValueError, 'identity or architecture'):
                github_update.install_github_update('storytold/photocraft')
        self.assertEqual(run.call_count, 1)

    def test_setup_rpm_update_installs_newer_matching_package(self):
        def download(_app, _arch, directory):
            path = Path(directory) / 'photocraft.rpm'
            path.write_bytes(b'rpm')
            return path

        with patch.object(github_update, '_installed', return_value={'photocraft': ('0.17.0', '1')}), \
             patch.object(github_update, '_latest_rpm', side_effect=download), \
             patch.object(github_update, '_newer', return_value=True), \
             patch.object(github_update.subprocess, 'run', side_effect=[
                 SimpleNamespace(stdout='photocraft|0.18.0|1|aarch64'),
                 SimpleNamespace(returncode=0)]) as run, \
             patch.object(github_update.os, 'uname', return_value=SimpleNamespace(machine='aarch64')):
            github_update.install_github_update('storytold/photocraft')
        self.assertEqual(run.call_args.args[0][:3],
                         ['pkexec', '/usr/libexec/infinityos-upgrade-system', '--local-rpm'])

    def _streaming_fixture(self):
        import launcher_media as media
        self.enterContext(patch.object(github_update.os, 'uname',
                                      return_value=SimpleNamespace(machine='x86_64')))
        self.enterContext(patch.object(github_update, '_installed', return_value={}))
        binary, first = media.paths('netflix', self.home)
        _, second = media.paths('hulu', self.home)
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b'old')
        binary.chmod(0o755)
        first.parent.mkdir(parents=True)
        first.write_text('custom Netflix shortcut')
        second.write_text('custom Hulu shortcut')
        return media.REPOSITORY, binary, first, second

    def test_streaming_services_share_one_update_without_rewriting_shortcuts(self):
        source, binary, first, second = self._streaming_fixture()
        digest = 'sha256:' + hashlib.sha256(b'new').hexdigest()
        def download(app, arch, directory):
            self.assertEqual((app.source, arch), (source, 'x86_64'))
            path = Path(directory) / 'new.AppImage'
            path.write_bytes(b'new')
            return path
        with patch.object(github_update, 'latest_appimage_asset',
                          return_value=({'tag_name': 'v1'}, {'digest': digest})) as fetch:
            updates, errors = github_update.check_github_updates(self.home)
            self.assertEqual(errors, [])
            self.assertEqual(updates, [{'kind': 'InfinityApps AppImage', 'source': source,
                                        'name': 'Streaming Service Launcher', 'version': 'v1'}])
            self.assertEqual(len(updater.install_commands(updates)), 1)
            with patch('launcher_backend._latest_appimage', side_effect=download):
                github_update.install_github_update(source, self.home)
            self.assertEqual(binary.read_bytes(), b'new')
            self.assertTrue(os.access(binary, os.X_OK))
            self.assertEqual(first.read_text(), 'custom Netflix shortcut')
            self.assertEqual(second.read_text(), 'custom Hulu shortcut')
            self.assertEqual(github_update.check_github_updates(self.home), ([], []))
            fetch.assert_called_once()

    def test_streaming_failure_and_last_service_removal_keep_previous_binary(self):
        source, binary, first, second = self._streaming_fixture()
        with patch('launcher_backend._latest_appimage', side_effect=RuntimeError('checksum')) as download:
            with self.assertRaisesRegex(RuntimeError, 'checksum'):
                github_update.install_github_update(source, self.home)
            first.unlink()
            second.unlink()
            with patch.object(github_update, 'latest_appimage_asset') as fetch:
                self.assertEqual(github_update.check_github_updates(self.home), ([], []))
                fetch.assert_not_called()
            with self.assertRaises(ValueError):
                github_update.install_github_update(source, self.home)
            download.assert_called_once()
        self.assertEqual(binary.read_bytes(), b'old')
        self.assertFalse(first.exists() or second.exists())

    def test_streaming_does_not_offer_x64_launcher_on_arm(self):
        source, binary, _, _ = self._streaming_fixture()
        with patch.object(github_update.os, 'uname', return_value=SimpleNamespace(machine='aarch64')), \
                patch.object(github_update, 'latest_appimage_asset') as fetch:
            self.assertEqual(github_update.check_github_updates(self.home), ([], []))
            fetch.assert_not_called()
            with self.assertRaises(ValueError):
                github_update.install_github_update(source, self.home)
        self.assertEqual(binary.read_bytes(), b'old')

    def test_twindesk_appimage_update_is_found_and_installed_by_updater(self):
        app = next(app for app in github_update.APPS if app.name == 'TwinDesk')
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            binary, desktop = github_update.appimage_paths(app, home)
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'old appimage')
            desktop.parent.mkdir(parents=True)
            desktop.write_text('[Desktop Entry]\nName=TwinDesk\n')
            release = {'tag_name': 'v2.4.0'}
            asset = {'digest': 'sha256:' + hashlib.sha256(b'new appimage').hexdigest()}
            with patch.object(github_update, '_installed', return_value={}), \
                 patch.object(github_update, 'latest_appimage_asset',
                              return_value=(release, asset)), \
                 patch.object(github_update.os, 'uname',
                              return_value=SimpleNamespace(machine='x86_64')):
                updates, errors = github_update.check_github_updates(home)
                self.assertEqual(errors, [])
                self.assertEqual(updates, [{'kind': 'InfinityApps AppImage',
                    'name': 'TwinDesk', 'version': 'v2.4.0', 'source': app.source}])
                self.assertEqual(updater.install_commands(updates), [
                    ('TwinDesk', ['python3', '/usr/share/infinityos/updater/github_update.py',
                                  app.source])])
                with patch.object(github_update, 'install') as install:
                    github_update.install_github_update(app.source, home)
                install.assert_called_once_with(app, home)

    def test_firmware_updates_are_listed_and_no_device_is_not_an_error(self):
        result = type('Result', (), {'stdout': '{"Devices": [{"Name": "Laptop BIOS", '
                                               '"Releases": [{"Version": "1.2", '
                                               '"RemoteId": "lvfs"}]}]}'})()
        self.assertEqual(checker.firmware_updates(result), [
            {'kind': 'Firmware', 'name': 'Laptop BIOS', 'version': '1.2', 'source': 'lvfs'}])
        self.assertEqual(checker.firmware_updates(type('Result', (),
            {'stdout': '{"Devices": []}'})()), [])

    def test_unsupported_firmware_device_does_not_raise_tray_warning(self):
        outputs = [
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 2, 'stdout': '',
                                'stderr': 'No updatable devices'})(),
        ]
        with patch.object(checker, '_run', side_effect=outputs):
            state = checker.check_updates()
        self.assertEqual(state['errors'], [])

    def test_firmware_check_failure_is_visible(self):
        outputs = [
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})(),
            type('Result', (), {'returncode': 1, 'stdout': '',
                                'stderr': 'fwupd service unavailable'})(),
        ]
        with patch.object(checker, '_run', side_effect=outputs):
            state = checker.check_updates()
        self.assertEqual(state['errors'], ['Firmware: fwupd service unavailable'])

    def test_progress_reports_download_and_install_counts(self):
        events = []
        parser = progress.UpdateProgress('System packages', lambda *event: events.append(event))
        parser.feed('Updating and loading repositories:')
        parser.feed('\x1b[1mDownloading 5/250\x1b[0m')
        parser.feed('Installing 38/250')
        self.assertEqual(events, [
            ('System packages', 'Checking repositories', None, None),
            ('System packages', 'Downloading', 5, 250),
            ('System packages', 'Installing', 38, 250)])

    def test_progress_reports_snapshot_number_before_download(self):
        events = []
        parser = progress.UpdateProgress('System packages', lambda *event: events.append(event))
        parser.feed('Infinity OS root snapshot #17 created.')
        parser.feed('Downloading 1/2')
        self.assertEqual(events, [
            ('System packages', 'Root snapshot #17 created', None, None),
            ('System packages', 'Downloading', 1, 2)])

    def test_privileged_upgrade_prepares_offline_without_installing_live(self):
        script = (SOURCE.parents[2] / 'libexec/infinityos-upgrade-system').read_text()
        self.assertIn('systemd-inhibit --what=shutdown:sleep', script)
        self.assertIn('/usr/share/infinityos/updater/pending.py', script)
        staging = (SOURCE / 'pending.py').read_text()
        self.assertIn('DNF_SYSTEM_UPGRADE_NO_REBOOT', staging)
        self.assertIn("['upgrade', '--offline'", staging)
        self.assertNotIn('snapper -c', script)
        self.assertNotIn('--allowerasing', script)

    def test_update_sections_preserve_order_and_cover_managed_tools(self):
        rows = [dict(kind=kind) for kind in ('RPM', 'Flatpak system', 'InfinityApps CLI', 'Firmware', 'Flatpak user')]
        self.assertEqual(updater.update_sections(rows), [
            ('System', [rows[0], rows[3]]), ('Applications', [rows[1], rows[2], rows[4]])])
        self.assertEqual(updater.update_sections(rows[:1]), [('System', rows[:1])])
        self.assertEqual(updater.update_sections([]), [])

    def test_offline_failure_and_pending_state_are_visible(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            trigger = root / 'trigger'
            (root / 'offline-update-result.json').write_text('{"status":"failed","snapshot":"17"}')
            (root / 'offline-update.log').write_text('Transaction failed')
            result = checker.offline_status(root, trigger)
            self.assertEqual(result['snapshot'], '17')
            self.assertEqual(result['log'], 'Transaction failed')
            (root / 'offline-update.log').unlink()
            self.assertEqual(checker.offline_status(root, trigger)['status'], 'failed')
            trigger.symlink_to(root)
            self.assertFalse(checker.offline_status(root, trigger).get('pending'))
            broken = checker.offline_status(root, trigger, root)
            self.assertFalse(broken['pending'])
            self.assertEqual(broken['phase'], 'prepare')
            (root / 'transaction.json').write_text('{"rpms":[]}')
            self.assertFalse(checker.offline_status(root, trigger, root)['pending'])
            (root / 'transaction.json').write_text('{"rpms":[{"action":"Upgrade","nevra":"fixture-2-1.x86_64"}]}')
            valid = checker.offline_status(root, trigger, root)
            self.assertTrue(valid['pending'])
            self.assertEqual(valid['packages'][0]['name'], 'fixture')

    def test_update_command_streams_carriage_return_progress(self):
        events = []
        command = [sys.executable, '-u', '-c',
                   'import sys; sys.stdout.write("Downloading 1/2\\rInstalling 2/2\\n")']
        result = progress.run_update_command('System packages', command,
                                             lambda *event: events.append(event))
        self.assertEqual(result.returncode, 0)
        self.assertIn(('System packages', 'Downloading', 1, 2), events)
        self.assertIn(('System packages', 'Installing', 2, 2), events)

    def test_system_updates_use_the_existing_authorization_session(self):
        events = []
        with patch.object(updater, 'run_privileged', return_value=subprocess.CompletedProcess(
                ['/usr/libexec/infinityos-upgrade-system'], 0, 'Installing 1/1', '')) as privileged:
            result = updater.apply_command('System packages',
                ['pkexec', '/usr/libexec/infinityos-upgrade-system'], lambda *event: events.append(event))
        self.assertEqual(result.returncode, 0)
        privileged.assert_called_once()
        self.assertEqual(privileged.call_args.args[0], ['/usr/libexec/infinityos-upgrade-system'])
        self.assertIn(('System packages', 'Authorizing', None, None), events)

    def test_authorization_phase_changes_when_installer_output_arrives(self):
        events = []
        parser = progress.UpdateProgress('System packages', lambda *event: events.append(event))
        parser.phase = 'Authorizing'
        parser.feed('Refreshing repository metadata')
        self.assertEqual(events, [('System packages', 'Preparing', None, None)])

    def test_setup_updates_run_in_process_to_share_authorization(self):
        with patch.object(updater, 'install_github_update') as install:
            result = updater.apply_command('PhotoCraft',
                ['python3', '/usr/share/infinityos/updater/github_update.py', 'storytold/photocraft'],
                lambda *_event: None)
        self.assertEqual(result.returncode, 0)
        install.assert_called_once_with('storytold/photocraft')


class RestartActionTests(unittest.TestCase):
    def test_restart_action_rechecks_queue_and_reports_failure(self):
        method = next(node for node in ast.walk(ast.parse(Path(updater.__file__).read_text()))
                      if isinstance(node, ast.FunctionDef) and node.name == 'on_refresh_action')
        for pending, returncode in [(False, 0), (True, 0), (True, 1)]:
            with self.subTest(pending=pending, returncode=returncode):
                command = Mock(return_value=SimpleNamespace(returncode=returncode, stdout='', stderr='denied'))
                state = {'updates': [{'kind': 'Flatpak user', 'name': 'not-downloaded'}]}
                namespace = {
                    'read_state': lambda: state,
                    'offline_status': lambda: {'pending': pending},
                    'update_rows': updater.update_rows, 'restart_ready': updater.restart_ready,
                    'run_update_command': command, 'tr': lambda value: value,
                    'threading': SimpleNamespace(Thread=lambda target, daemon: SimpleNamespace(start=target)),
                    'GLib': SimpleNamespace(idle_add=lambda callback, *args: callback(*args)),
                }
                exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), 'exec'), namespace)
                app = SimpleNamespace(busy=False, restart_ready=True, hold=Mock(), render=Mock(),
                                      report_progress=Mock(), finish_error=Mock(), finish_refresh=Mock())
                namespace['on_refresh_action'](app, None)
                if not pending:
                    command.assert_not_called()
                    app.hold.assert_not_called()
                else:
                    self.assertEqual(command.call_args.args[1], ['/usr/bin/systemctl', 'reboot'])
                    app.hold.assert_called_once()
                    if returncode:
                        app.finish_error.assert_called_once()
                        self.assertIn('denied', app.finish_error.call_args.args[0])
                    else:
                        app.finish_refresh.assert_called_once_with(state)

    def test_restart_is_available_whenever_a_transaction_is_downloaded(self):
        for offline, expected in [({}, False), ({'pending': False}, False),
                                  ({'pending': True}, True)]:
            with self.subTest(offline=offline):
                self.assertEqual(updater.restart_ready(offline), expected)


if __name__ == '__main__':
    unittest.main()
