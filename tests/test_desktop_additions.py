import ast
import configparser
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]

class DesktopAdditionsTests(unittest.TestCase):
    def test_recover_only_linked_nonempty_custom_folders_without_moving_apps(self):
        repair = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))['restore_grid_folders']
        shell, gio = Mock(), Mock()
        active, games, deleted, moved, saved, stale = [f'{n:08}-aaaa-bbbb-cccc-123456789012' for n in range(6)]
        shell.get_value.return_value.unpack.return_value = [
            {active: {}, games: {}, 'foo.desktop': {}}, {games: {}, deleted: {}, moved: {}}]
        folders = gio.Settings.new.return_value
        current = ['Utilities', 'Android', active]
        folders.get_strv.return_value = current
        folders.set_strv.return_value = True
        def folder(schema, path):
            key = path.split('/')[-2]
            self.assertNotEqual(key, stale)
            apps = {active: ['moved.desktop'], games: ['game.desktop'], moved: ['moved.desktop'],
                    deleted: [], saved: ['extra.desktop']}.get(key, [])
            item = Mock()
            item.get_string.return_value = '' if key == deleted else 'Games'
            item.get_strv.side_effect = {'apps': apps, 'excluded-apps': []}.__getitem__
            return item
        gio.Settings.new_with_path.side_effect = folder
        snapshot = ['System', active, games, saved, '../invalid']
        self.assertTrue(repair(gio, shell, snapshot))
        folders.set_strv.assert_called_once_with('folder-children', [*current, games, saved])
        folders.set_strv.reset_mock()
        folders.get_strv.return_value = [*current, games, saved]
        self.assertFalse(repair(gio, shell, snapshot))
        folders.get_strv.side_effect = [current, [*current, 'New']]
        self.assertFalse(repair(gio, shell, snapshot))
        folders.set_strv.assert_not_called()

    def test_native_apps_are_protected_on_upgrades(self):
        name = 'etc/dnf/protected.d/infinityos-desktop.conf'
        self.assertEqual(set((ROOT / 'root' / name).read_text().split()), {'chromium', 'flatseal'})
        spec = (ROOT / 'packages/infinityos-shell-extensions/infinityos-shell-extensions.spec').read_text()
        self.assertIn('%config(noreplace) /' + name, spec)
        self.assertIn('$source_root/' + name, (ROOT / 'packages/build-rpm.sh').read_text())
        for package in ('chromium', 'flatseal'):
            self.assertRegex(spec, rf'(?m)^Requires:\s+{package}$')

    def test_nvidia_preview_switches_back_and_preserves_custom_services(self):
        configure = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))['configure_preview']
        service = ROOT / 'root/usr/share/infinityos/nvidia-preview.service'
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            target = data / 'dbus-1/services/org.gnome.NautilusPreviewer.service'
            self.assertFalse(configure(data, use_gl=False, service=service))
            self.assertTrue(configure(data, use_gl=True, service=service))
            self.assertEqual(target.readlink(), service)
            self.assertFalse(configure(data, use_gl=True, service=service))
            self.assertTrue(configure(data, use_gl=False, service=service))
            target.write_text('user service')
            for enabled in (True, False):
                self.assertFalse(configure(data, use_gl=enabled, service=service))
            self.assertEqual(target.read_text(), 'user service')

    def test_existing_account_drops_only_the_retired_system_lockscreen(self):
        funcs = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))
        retired = funcs['RETIRED_LOCKSCREEN']
        settings = Mock()
        settings.get_value.return_value.unpack.return_value = []
        settings.get_strv.return_value = ['custom@test', retired, 'panel@test']
        gi = Mock()
        gi.Gio.Settings.new.return_value = settings
        with tempfile.TemporaryDirectory() as directory, patch.dict('sys.modules', {'gi.repository': gi}), \
                patch.dict('os.environ', {'XDG_STATE_HOME': directory, 'XDG_DATA_HOME': directory}):
            marker = Path(directory) / 'infinityos/desktop-additions-v1'
            marker.parent.mkdir()
            marker.touch()
            (marker.parent / 'media-controls-v1').touch()
            (marker.parent / 'security-v1').touch()
            (marker.parent / 'gamehelper-v1').touch()
            (marker.parent / 'phone-panel-v1').touch()
            (marker.parent / 'recent-windows-v1').touch()
            (marker.parent / 'welcome-folder-v1').touch()
            (marker.parent / 'utilities-launchers-v1').touch()
            (marker.parent / 'lact-folder-v1').touch()
            (marker.parent / 'flatseal-folder-v1').touch()
            (marker.parent / 'chromium-folder-v1').touch()
            self.assertEqual(funcs['main'](), 0)
            settings.set_strv.assert_called_once_with('enabled-extensions', ['custom@test', 'panel@test'])
            gi.Gio.Settings.new.assert_called_once_with('org.gnome.shell')

            # A separately installed copy belongs to the user.
            (Path(directory) / 'gnome-shell/extensions' / retired).mkdir(parents=True)
            settings.set_strv.reset_mock()
            self.assertEqual(funcs['main'](), 0)
            settings.set_strv.assert_not_called()

    def test_media_migration_replaces_nowplay_once_and_retries_failed_write(self):
        funcs = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))
        shell = Mock()
        shell.get_value.return_value.unpack.return_value = []
        shell.get_strv.side_effect = lambda key: enabled.copy() if key == 'enabled-extensions' else disabled.copy()
        shell.set_strv.return_value = False
        gi = Mock()
        gi.Gio.Settings.new.return_value = shell
        enabled = ['custom@test', funcs['RETIRED_MEDIA'], 'panel@test', funcs['UPSTREAM_MEDIA_CONTROLS']]
        disabled = []
        replacement = funcs['MEDIA_CONTROLS']

        with tempfile.TemporaryDirectory() as directory, patch.dict('sys.modules', {'gi.repository': gi}), \
                patch.dict('os.environ', {'XDG_STATE_HOME': directory, 'XDG_DATA_HOME': directory}):
            state = Path(directory) / 'infinityos'
            state.mkdir()
            (state / 'desktop-additions-v1').touch()
            (state / 'security-v1').touch()
            (state / 'gamehelper-v1').touch()
            (state / 'phone-panel-v1').touch()
            (state / 'recent-windows-v1').touch()
            (state / 'welcome-folder-v1').touch()
            (state / 'utilities-launchers-v1').touch()
            (state / 'lact-folder-v1').touch()
            (state / 'flatseal-folder-v1').touch()
            (state / 'chromium-folder-v1').touch()
            marker = state / 'media-controls-v1'
            self.assertEqual(funcs['main'](), 1)
            self.assertFalse(marker.exists())

            shell.set_strv.reset_mock()
            shell.set_strv.return_value = True
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_called_once_with('enabled-extensions', ['custom@test', 'panel@test', replacement])
            self.assertTrue(marker.exists())
            gi.Gio.Settings.new.assert_called_with('org.gnome.shell')

            # A later user choice to turn off the replacement stays in effect.
            enabled[:] = ['custom@test', 'panel@test']
            shell.set_strv.reset_mock()
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_not_called()

            # A copy of Media Controls already disabled before upgrading stays disabled.
            marker.unlink()
            disabled.append(replacement)
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_not_called()

    def test_gamehelper_migration(self):
        self.check_extension_migration('launcher@infinityos.eu', 'gamehelper')

    def test_recent_windows_migration_respects_disabled_extensions_and_user_changes(self):
        self.check_extension_migration('recent-windows@infinityos.org', 'recent-windows')

    def check_extension_migration(self, uuid, target):
        funcs = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))
        gi = Mock()
        shell = gi.Gio.Settings.new.return_value
        disabled = [uuid]
        shell.get_value.return_value.unpack.return_value = []
        shell.get_strv.side_effect = lambda key: ['custom@test'] if key == 'enabled-extensions' else disabled

        with tempfile.TemporaryDirectory() as directory, patch.dict('sys.modules', {'gi.repository': gi}), \
                patch.dict('os.environ', {'XDG_STATE_HOME': directory, 'XDG_DATA_HOME': directory}):
            state = Path(directory) / 'infinityos'
            state.mkdir()
            for name in ('desktop-additions', 'gamehelper', 'recent-windows', 'phone-panel', 'media-controls',
                         'security', 'welcome-folder', 'utilities-launchers', 'chromium-folder', 'lact-folder',
                         'flatseal-folder'):
                if name != target:
                    (state / f'{name}-v1').touch()
            marker = state / f'{target}-v1'
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_not_called()
            marker.unlink()
            disabled.clear()
            shell.set_strv.return_value = False
            self.assertEqual(funcs['main'](), 1)
            self.assertFalse(marker.exists())
            shell.set_strv.reset_mock()
            shell.set_strv.return_value = True
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_called_once_with('enabled-extensions', ['custom@test', uuid])
            shell.set_strv.reset_mock()
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_not_called()

    def test_security_migration_enables_lockscreen_and_system_folder_icons_once(self):
        funcs = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))
        enabled = ['panel@test']
        disabled = []
        folder_apps = ['org.gnome.Logs.desktop']
        shell = Mock()
        shell.get_value.return_value.unpack.return_value = []
        shell.get_strv.side_effect = lambda key: enabled.copy() if key == 'enabled-extensions' else disabled.copy()
        shell.set_strv.return_value = True
        folder = Mock()
        folder.get_strv.return_value = folder_apps.copy()
        folder.set_strv.return_value = True
        gi = Mock()
        gi.Gio.Settings.new.return_value = shell
        gi.Gio.Settings.new_with_path.return_value = folder

        with tempfile.TemporaryDirectory() as directory, patch.dict('sys.modules', {'gi.repository': gi}), \
                patch.dict('os.environ', {'XDG_STATE_HOME': directory, 'XDG_DATA_HOME': directory}):
            state = Path(directory) / 'infinityos'
            state.mkdir()
            (state / 'desktop-additions-v1').touch()
            (state / 'gamehelper-v1').touch()
            (state / 'phone-panel-v1').touch()
            (state / 'recent-windows-v1').touch()
            (state / 'media-controls-v1').touch()
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_called_once_with(
                'enabled-extensions', ['panel@test', 'infinity-security@infinityos.org']
            )
            folder.set_strv.assert_called_once_with(
                'apps',
                ['org.gnome.Logs.desktop', 'org.infinityos.ClamAV.desktop', 'org.infinityos.Yara.desktop',
                 'org.infinityos.Welcome.desktop'],
            )
            self.assertTrue((state / 'security-v1').exists())

            shell.set_strv.reset_mock()
            folder.set_strv.reset_mock()
            self.assertEqual(funcs['main'](), 0)
            shell.set_strv.assert_not_called()
            folder.set_strv.assert_not_called()

    def test_system_defaults_group_launcher_chromium_only(self):
        defaults = configparser.ConfigParser()
        defaults.read(ROOT / 'root/usr/share/infinityos/gnome-defaults')
        apps = ast.literal_eval(defaults['org/gnome/desktop/app-folders/folders/System']['apps'])
        self.assertEqual(apps.count('chromium-browser.desktop'), 1)
        self.assertNotIn('org.chromium.Chromium.desktop', apps)
        self.assertNotIn('eu.infinityos.InfinityLauncher.desktop', apps)

    def test_utilities_defaults_include_warp_nvidia_and_lact_and_hide_fluxcast(self):
        defaults = configparser.ConfigParser()
        defaults.read(ROOT / 'root/usr/share/infinityos/gnome-defaults')
        folder_path = 'org/gnome/desktop/app-folders'
        self.assertIn('Utilities', ast.literal_eval(defaults[folder_path]['folder-children']))
        utilities = defaults[f'{folder_path}/folders/Utilities']
        self.assertEqual(ast.literal_eval(utilities['name']), 'X-GNOME-Shell-Utilities.directory')
        self.assertTrue(utilities.getboolean('translate'))
        apps = ast.literal_eval(utilities['apps'])
        self.assertEqual(apps[-4:], ['app.drey.Warp.desktop', 'nvidia-settings.desktop',
                                    'io.github.ilya_zlobintsev.LACT.desktop', 'com.github.tchx84.Flatseal.desktop'])
        self.assertEqual(len(apps), len(set(apps)))
        self.assertNotIn('fluxcast.desktop', apps)

    def test_utilities_migration_adds_launchers_to_custom_list_once(self):
        self.check_folder_migration('Utilities', 'utilities-launchers-v1', 'app.drey.Warp.desktop')

    def test_lact_migration_runs_after_previous_utilities_migration(self):
        self.check_folder_migration('Utilities', 'lact-folder-v1', 'io.github.ilya_zlobintsev.LACT.desktop')

    def test_flatseal_migration_runs_after_previous_utilities_migrations(self):
        self.check_folder_migration('Utilities', 'flatseal-folder-v1', 'com.github.tchx84.Flatseal.desktop')

    def test_chromium_migration_adds_to_custom_system_list_once(self):
        self.check_folder_migration('System', 'chromium-folder-v1', 'chromium-browser.desktop')

    def check_folder_migration(self, target, migration, app):
        funcs = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))
        shell, folders, folder, graphics = Mock(), Mock(), Mock(), Mock()
        shell.get_value.return_value.unpack.return_value = []
        shell.get_strv.return_value = []
        folders.get_strv.return_value = [target, 'Graphics']
        folder.get_strv.side_effect = {
            'apps': ['org.gnome.Logs.desktop'],
            'excluded-apps': ['nvidia-settings.desktop'],
        }.__getitem__
        graphics.get_strv.side_effect = {'apps': ['nvidia-settings.desktop'], 'excluded-apps': []}.__getitem__
        gi = Mock()
        gi.Gio.Settings.new.side_effect = {'org.gnome.shell': shell,
                                           'org.gnome.desktop.app-folders': folders}.__getitem__
        gi.Gio.Settings.new_with_path.side_effect = (
            lambda schema, path: {target: folder, 'Graphics': graphics}[path.strip('/').split('/')[-1]]
        )

        with tempfile.TemporaryDirectory() as directory, patch.dict('sys.modules', {'gi.repository': gi}), \
                patch.dict('os.environ', {'XDG_STATE_HOME': directory, 'XDG_DATA_HOME': directory}):
            state = Path(directory) / 'infinityos'
            state.mkdir()
            for name in ('desktop-additions', 'gamehelper', 'phone-panel', 'recent-windows', 'media-controls', 'security', 'welcome-folder'):
                (state / f'{name}-v1').touch()
            marker = state / migration
            for other in ('utilities-launchers-v1', 'chromium-folder-v1', 'lact-folder-v1', 'flatseal-folder-v1'):
                if other != migration:
                    (state / other).touch()
            folder.set_strv.return_value = False
            self.assertEqual(funcs['main'](), 1)
            self.assertFalse(marker.exists())

            folder.set_strv.reset_mock()
            folder.set_strv.return_value = True
            self.assertEqual(funcs['main'](), 0)
            folder.set_strv.assert_called_once_with('apps', ['org.gnome.Logs.desktop', app])
            self.assertTrue(marker.exists())

            folder.set_strv.reset_mock()
            self.assertEqual(funcs['main'](), 0)
            folder.set_strv.assert_not_called()

    def test_utilities_migration_leaves_default_settings_and_removed_folders_alone(self):
        funcs = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))
        gio = Mock()
        gio.Settings.new.return_value.get_strv.return_value = ['Utilities']
        utilities = gio.Settings.new_with_path.return_value
        utilities.get_user_value.return_value = None
        utilities.get_strv.return_value = []
        self.assertTrue(funcs['migrate_folder_apps'](gio, 'Utilities', funcs['UTILITIES_APPS']))
        utilities.set_strv.assert_not_called()

        gio.Settings.new.return_value.get_strv.return_value = ['System']
        gio.Settings.new_with_path.reset_mock()
        self.assertTrue(funcs['migrate_folder_apps'](gio, 'Utilities', funcs['UTILITIES_APPS']))
        gio.Settings.new_with_path.assert_not_called()

    def test_chromium_migration_respects_existing_placement_and_exclusions(self):
        migrate = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))['migrate_folder_apps']
        gio, system, browsers = Mock(), Mock(), Mock()
        gio.Settings.new.return_value.get_strv.return_value = ['System', 'Browsers']
        gio.Settings.new_with_path.side_effect = lambda schema, path: system if path.endswith('/System/') else browsers
        chromium = 'chromium-browser.desktop'
        for apps, excluded, elsewhere in (([chromium], [], []), ([], [chromium], []), ([], [], [chromium])):
            system.get_strv.side_effect = {'apps': apps, 'excluded-apps': excluded}.__getitem__
            browsers.get_strv.side_effect = {'apps': elsewhere, 'excluded-apps': []}.__getitem__
            self.assertTrue(migrate(gio, 'System', (chromium,)))
            system.set_strv.assert_not_called()
            browsers.set_strv.assert_not_called()

        # A custom Browsers folder may coexist with a System folder that
        # inherits the new defaults. Exclude only the duplicate shortcut.
        system.get_user_value.return_value = None
        system.get_strv.side_effect = {'apps': [chromium], 'excluded-apps': ['other.desktop']}.__getitem__
        browsers.get_strv.side_effect = {'apps': [chromium], 'excluded-apps': []}.__getitem__
        self.assertTrue(migrate(gio, 'System', (chromium,)))
        system.set_strv.assert_called_once_with('excluded-apps', ['other.desktop', chromium])

    def test_migration_is_additive_and_does_not_replace_custom_shortcuts(self):
        funcs = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))
        current = ['ghostty@infinityos.org']
        updated = funcs['with_extensions'](current)
        self.assertEqual(updated[0], current[0])
        self.assertEqual(funcs['with_extensions'](updated), updated)
        shortcuts = ['<Super>space', '<Alt>F2']
        self.assertEqual(funcs['without_launcher_conflict'](shortcuts), ['<Super><Alt>space', '<Alt>F2'])
        self.assertEqual(funcs['without_launcher_conflict'](['<Control>space']), ['<Control>space'])

    def test_both_extensions_are_bundled_and_packaged_with_schemas_and_licenses(self):
        spec = (ROOT / 'packages/infinityos-shell-extensions/infinityos-shell-extensions.spec').read_text()
        defaults = (ROOT / 'root/usr/share/infinityos/gnome-defaults').read_text()
        for uuid in ('media-controller@infinityos.org', 'raccoonlauncher@shimafallah.github.io'):
            folder = ROOT / 'root/usr/share/gnome-shell/extensions' / uuid
            metadata = json.loads((folder / 'metadata.json').read_text())
            self.assertIn('51', metadata['shell-version'])
            self.assertTrue((folder / 'LICENSE').is_file())
            self.assertTrue((folder / 'schemas' / (metadata['settings-schema'] + '.gschema.xml')).is_file())
            self.assertIn('/usr/share/gnome-shell/extensions/' + uuid + '/', spec)
            self.assertIn(uuid, defaults)
        sec_folder = ROOT / 'root/usr/share/gnome-shell/extensions/infinity-security@infinityos.org'
        sec_meta = json.loads((sec_folder / 'metadata.json').read_text())
        self.assertIn('51', sec_meta['shell-version'])
        self.assertEqual(sec_meta['session-modes'], ['user', 'unlock-dialog'])
        self.assertTrue((sec_folder / 'LICENSE').is_file())
        self.assertIn('/usr/share/gnome-shell/extensions/infinity-security@infinityos.org/', spec)
        self.assertIn('infinity-security@infinityos.org', defaults)
        for desktop_id in ('org.infinityos.ClamAV.desktop', 'org.infinityos.Yara.desktop', 'org.infinityos.Welcome.desktop'):
            self.assertIn(desktop_id, defaults)
        self.assertNotIn('nowplay@LalaloyXyz', defaults)
        self.assertFalse((ROOT / 'root/usr/share/gnome-shell/extensions/nowplay@LalaloyXyz').exists())
        self.assertIn('Requires:       gnome-rounded-blur', spec)
