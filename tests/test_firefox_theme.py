import os
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'root/usr/bin/infinityos-firefox-theme'
THEME = ROOT / 'root/usr/share/infinityos/firefox/compact'
ff = runpy.run_path(str(SCRIPT))


class FirefoxThemeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.config = self.home / '.config'
        self.data = self.home / '.local/share'
        self.root = self.config / 'mozilla/firefox'

    def sync(self, mode='sync', theme=THEME):
        ff['sync'](self.home, self.config, self.data, theme, mode)

    def existing(self, name='test.default-release', app='/usr/lib64/firefox'):
        path = self.root / name
        path.mkdir(parents=True)
        with (self.root / 'profiles.ini').open('a') as f:
            f.write(f'[Profile{name}]\nIsRelative=1\nPath={name}\n')
        (path / 'compatibility.ini').write_text(f'[Compatibility]\nLastPlatformDir={app}\n')
        (path / 'prefs.js').write_text('user_pref("browser.startup.page", 3);\n')
        return path

    def links(self, profile):
        for name in ff['SHEETS']:
            self.assertEqual((profile / 'chrome' / name).readlink(), THEME / name)

    def test_fresh_first_launch_and_second_login(self):
        self.sync()
        profile, = self.root.glob('*.default-release')
        self.links(profile)
        self.assertIn(ff['ENABLE'], (profile / 'prefs.js').read_text())
        self.assertIn('Path=' + profile.name, (self.root / 'profiles.ini').read_text())
        self.assertEqual(0o700, profile.stat().st_mode & 0o777)
        self.sync()
        self.assertFalse((profile / 'user.js').exists())
        self.assertEqual([profile], list(self.root.glob('*.default-release')))

    def test_existing_unmodified_registry_and_preferences(self):
        profile = self.existing()
        prefs, registry = profile / 'prefs.js', self.root / 'profiles.ini'
        before = (prefs.read_bytes(), registry.read_bytes())
        self.sync()
        self.sync()
        self.links(profile)
        self.assertEqual(before, (prefs.read_bytes(), registry.read_bytes()))
        self.assertEqual((profile / 'user.js').read_text(), ff['BOOTSTRAP'])
        prefs.write_text(prefs.read_text() + ff['ENABLE'] + '\n')
        self.sync()
        self.assertFalse((profile / 'user.js').exists())
        self.links(profile)

    def test_skip_custom_profiles_and_other_browsers(self):
        for i, file in enumerate(('user.js', 'chrome/userChrome.css', 'chrome/userContent.css')):
            p = self.existing('custom' + str(i))
            (p / 'chrome').mkdir()
            (p / file).write_text('custom')
        for i, pref in enumerate(('user_pref("extensions.activeThemeID", "custom");',
                                  'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", false);')):
            p = self.existing('custompref' + str(i))
            (p / 'prefs.js').write_text(pref)
        self.existing('foreign', '/opt/firefox-dev')
        self.sync()
        self.assertFalse(any(f.is_symlink() for f in self.root.rglob('*')))
        self.assertEqual((self.root / 'custom0/user.js').read_text(), 'custom')
        self.assertEqual((self.root / 'custom1/chrome/userChrome.css').read_text(), 'custom')

    def test_disable_and_reenable(self):
        profile = self.existing()
        self.sync()
        self.sync('disable')
        self.sync()
        self.assertFalse(list((profile / 'chrome').iterdir()))
        self.assertFalse((profile / 'user.js').exists())
        self.sync('enable')
        self.links(profile)
        path = profile / 'chrome/userContent.css'
        path.unlink()
        path.write_text('custom')
        (profile / 'user.js').write_text('custom')
        self.sync('disable')
        self.assertEqual(path.read_text(), 'custom')
        self.assertEqual((profile / 'user.js').read_text(), 'custom')

    def test_symlinks_and_relative_path_escape(self):
        outside = self.home / 'outside'
        outside.mkdir()
        (self.existing() / 'chrome').symlink_to(outside)
        (self.existing('custom') / 'user.js').symlink_to(outside / 'missing')
        with (self.root / 'profiles.ini').open('a') as f:
            f.write('[Profile4]\nIsRelative=1\nPath=../../outside\n[Profile5]\nIsRelative=0\nPath=/tmp\n')
        self.sync()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.root / 'custom/chrome').exists())

    def test_legacy_location_and_multiple_profiles(self):
        self.root = self.home / '.mozilla/firefox'
        a = self.existing()
        b = self.existing('second')
        self.sync()
        self.links(a)
        self.links(b)
        self.assertFalse((self.config / 'mozilla').exists())

    def test_theme_is_paired_with_the_desktop_package(self):
        spec = (ROOT / 'packages/infinityos-shell-extensions/infinityos-shell-extensions.spec').read_text()
        build = (ROOT / 'packages/build-rpm.sh').read_text()
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        self.assertIn('/usr/share/infinityos/firefox/compact/', spec)
        unit = 'infinityos-firefox-theme.service'
        self.assertIn('graphical-session-pre.target.wants/' + unit, spec)
        self.assertIn('graphical-session-pre.target.wants/' + unit, build)
        self.assertIn('ConditionKernelCommandLine=!rd.live.image',
                      (ROOT / 'root/usr/lib/systemd/user' / unit).read_text())
        self.assertIn('url("chrome://browser/content/browser.xhtml")', (THEME / 'userChrome.css').read_text())
        css = (THEME / 'userContent.css').read_text()
        self.assertIn('url("about:newtab"), url("about:home")', css)
        self.assertNotIn('url-prefix(', css)
        for paper in ('mist', 'nocturne'):
            self.assertIn(f'infinityos-{paper}.png', css)
