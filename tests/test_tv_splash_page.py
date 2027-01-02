import os
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gdk, Gtk
except (ImportError, ValueError):
    Gtk = None


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(Gtk, 'GTK requires Fedora and a display')
class SteamSplashPageTests(unittest.TestCase):
    def test_splash_stays_black_with_white_localized_text_in_the_light_theme(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        import cairo
        gi.require_foreign('cairo')

        self.enterContext(patch.dict(os.environ, {'LANGUAGE': 'pl'}))
        self.enterContext(patch.object(sys, 'path', [str(ROOT / 'packages/infinity-setup/root/usr/share/infinityos'), *sys.path]))
        splash = runpy.run_path(str(ROOT / 'root/usr/libexec/infinityos-tv-steam-splash'),
                               run_name='infinityosSteamSplash')
        boot = splash['SteamBoot']
        theme = Gtk.CssProvider()
        theme.load_from_path(str(ROOT / 'root/usr/share/themes/Orchis-Purple-Light-Compact/gtk-4.0/gtk.css'))
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(display, theme, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.addCleanup(Gtk.StyleContext.remove_provider_for_display, display, theme)

        app = boot(['steam'])
        app.register(None)
        with patch.object(boot, 'start_steam'):
            app.activate()
        window = app.get_active_window()
        self.addCleanup(window.destroy)

        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 32, 32)
        Gtk.render_background(window.get_style_context(), cairo.Context(surface), 0, 0, 32, 32)
        surface.flush()
        self.assertEqual(int.from_bytes(surface.get_data()[:4], sys.byteorder), 0xff000000)

        labels = [child for child in window.get_child() if isinstance(child, Gtk.Label)]
        self.assertEqual([label.get_text() for label in labels], [
            'Uruchamianie Steam', 'Steam może pobierać aktualizacje.\nMoże to potrwać kilka minut.',
        ])
        for label in labels:
            color = label.get_color()
            self.assertEqual((color.red, color.green, color.blue, color.alpha), (1, 1, 1, 1))
