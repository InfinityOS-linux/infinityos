import importlib.util
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ICONS = runpy.run_path(str(ROOT / 'packages/infinityos-shell-extensions/infinity_icons.py'))


class InfinityIconsTests(unittest.TestCase):
    def test_artwork_and_open_states(self):
        for key in ICONS['SYMBOLS']:
            closed, opened = (ICONS['folder'](key, flag) for flag in (False, True))
            self.assertNotEqual(closed, opened)
            for svg in (closed, opened):
                ET.fromstring(svg)
                self.assertIn('id="tab"', svg)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            ICONS['core'](directory)
            for icon in directory.glob('*.svg'):
                self.assertEqual(icon.read_bytes(), (ROOT / 'root/usr/share/infinityos/folder-icons' / icon.name).read_bytes())

    def test_graphite_launchers_and_navigation(self):
        launcher = (ROOT / 'packages/infinity-setup/root/usr/share/infinityos/launcher.py').read_text()
        self.assertIn('if theme.has_icon(graphite):', launcher)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            ICONS['launchers'](directory)
            for name in ICONS['NAV_MARKS']:
                self.assertIn(f'"{name}-symbolic"', launcher)
                ET.parse(directory / ('infinityapps-' + name + '.svg'))
            for name in ICONS['APP_MARKS']:
                ET.parse(directory / (name + '.svg'))
            self.assertEqual((directory / 'infinity-setup.svg').read_bytes(),
                             (directory / 'org.infinityos.Setup.svg').read_bytes())

    @unittest.skipUnless(importlib.util.find_spec('gi') and shutil.which('bsdtar'), 'requires librsvg and bsdtar')
    def test_full_build(self):
        import gi
        try:
            gi.require_version('Rsvg', '2.0')
        except ValueError:
            self.skipTest('requires librsvg')
        with tempfile.TemporaryDirectory() as tmp:
            theme = Path(tmp) / 'InfinityIcons'
            ICONS['build'](ROOT / 'root/usr', theme)
            self.assertGreater(len(list(theme.rglob('*.svg'))), 23000)
            self.assertNotIn('kora', (theme / 'index.theme').read_text().lower())
            self.assertTrue((theme / 'COPYING').is_file())
            places = theme / 'places/scalable'
            for icon in places.glob('folder*.svg'):
                self.assertIn('id="tab"', icon.read_text(), icon.name)
            for name in ('user-trash', 'user-trash-full'):
                icon = places / (name + '.svg')
                self.assertEqual(icon.read_bytes(), (theme / 'status/scalable' / icon.name).read_bytes())
                self.assertEqual('id="contents"' in icon.read_text(), name.endswith('full'))
            self.assertIn('fill:#393747', (theme / 'mimetypes/scalable/application-zip.svg').read_text())

    def test_only_our_preview_links_retire_when_system_icons_arrive(self):
        from unittest.mock import Mock
        retire = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))['retire_icon_preview']
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            system = data / 'packaged'
            link = data / 'icons/InfinityIcons'
            preview = data / 'infinityos/InfinityIcons-preview'
            for path in (system, link.parent, preview / 'applications', preview / 'theme', data / 'applications'):
                path.mkdir(parents=True)
            link.symlink_to(preview / 'theme')
            icon = preview / 'applications/app.desktop'
            icon.touch()
            shortcut = data / 'applications/app.desktop'
            shortcut.symlink_to(icon)
            other = data / 'applications/other.desktop'
            other.touch()
            (preview / 'applications/other.desktop').touch()
            glib = Mock()
            glib.get_user_special_dir.return_value = None
            retire(data, None, glib, system)
            self.assertTrue(link.exists() and shortcut.exists())
            (system / 'index.theme').touch()
            retire(data, None, glib, system)
            self.assertFalse(link.is_symlink() or shortcut.is_symlink())
            self.assertTrue(other.is_file() and icon.is_file())

    def test_downloads_fan_layers_and_preview_handoff(self):
        dock = Path('gnome-shell/extensions/dash2dock-animated@infinityos.org')
        art = ROOT / 'root/usr/share' / dock / 'apps/downloads.svg'
        self.assertEqual(art.read_text(), ICONS['dock_downloads']())
        svg = ET.parse(art).getroot()
        self.assertEqual([layer.get('id') for layer in svg[1:]], ['back', 'cover'])
        self.assertEqual(svg[-1][-1].get('d'), ICONS['MARKS']['download'])
        retire = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-enable-desktop-additions'))['retire_icon_preview']
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / 'data'
            share = Path(tmp) / 'usr/share'
            link = data / dock
            preview = data / 'infinityos/InfinityIcons-preview' / dock.name
            link.parent.mkdir(parents=True)
            preview.mkdir(parents=True)
            system = share / 'icons/InfinityIcons'
            link.symlink_to(preview)
            retire(data, None, None, system)
            self.assertTrue(link.is_symlink())
            (share / dock).mkdir(parents=True)
            (share / dock / 'downloadsMotion.js').touch()
            retire(data, None, None, system)
            self.assertFalse(link.is_symlink())
            self.assertTrue(preview.is_dir())
            link.symlink_to(data / 'other')
            retire(data, None, None, system)
            self.assertTrue(link.is_symlink())
