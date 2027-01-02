"""Focus, motion preference and frame timing for the shared launcher shadow."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk
except (ImportError, ValueError):
    Gtk = None


@unittest.skipUnless(Gtk, 'requires GTK 4')
class ChromaWindowTests(unittest.TestCase):
    def setUp(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                               'packages/infinity-setup/root/usr/share/infinityos'))
        self.addCleanup(sys.path.pop, 0)
        from launcher_window import ChromaWindow
        self.window = ChromaWindow(width=1020, compact_width=950)
        self.addCleanup(self.window.destroy)
        self.clock = Mock()
        self.clock.get_frame_time.return_value = 0
        self.settings = Mock()
        self.settings.get_property.return_value = True
        self.enterContext(patch.multiple(self.window, get_mapped=lambda: True,
                                         is_active=Mock(return_value=True),
                                         get_frame_clock=lambda: self.clock,
                                         get_settings=lambda: self.settings,
                                         add_tick_callback=Mock(return_value=4),
                                         remove_tick_callback=Mock()))

    def test_slow_rotation_and_focus_fade(self):
        window = self.window
        angle = window._angle
        window._sync_shadow()
        tick = window.add_tick_callback.call_args.args[0]
        self.clock.get_frame_time.return_value = 12_000_000
        self.assertTrue(tick(window, self.clock))
        self.assertEqual(window._alpha, 1)
        self.assertAlmostEqual((window._angle - angle) % 360, 90)
        window.is_active.return_value = False
        window._sync_shadow()
        self.clock.get_frame_time.return_value += 400_000
        self.assertTrue(tick(window, self.clock))
        self.assertTrue(0 < window._alpha < 1)
        self.clock.get_frame_time.return_value += 500_000
        self.assertFalse(tick(window, self.clock))
        self.assertEqual((window._tick, window._alpha), (0, 0))

    def test_reduced_motion_stops_rotation_and_keeps_focus_indication(self):
        window = self.window
        window._sync_shadow()
        self.settings.get_property.return_value = False
        window._sync_shadow()
        window.remove_tick_callback.assert_called_once_with(4)
        self.assertEqual((window._tick, window._alpha), (0, 1))
        window.is_active.return_value = False
        window._sync_shadow()
        self.assertEqual((window._tick, window._alpha), (0, 0))
