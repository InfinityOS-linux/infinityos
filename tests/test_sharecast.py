# SPDX-License-Identifier: GPL-3.0-or-later
"""Share settings can be checked without a GNOME session or a portal."""
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import MagicMock, patch


sender = Path(__file__).resolve().parents[1] / 'packages/sharecast/share.py'
with patch.object(sys, 'path', sys.path.copy()), patch.dict(sys.modules, {
        'gi': MagicMock(), 'gi.repository': MagicMock(), 'capture.portal_capture': MagicMock()}):
    share = runpy.run_path(str(sender))
wide_sizes = share['wide_sizes']
wide_presets = share['wide_presets']
target_rate = share['target_rate']


class ShareQualityTests(unittest.TestCase):
    def test_only_landscape_ultrawides(self):
        other = [(1920, 1080, 1), (1440, 3440, 1), (5120, 1440, 1), (0, 0, 1)]
        self.assertEqual(wide_sizes(other), [])
        self.assertEqual(wide_sizes(other + [(2560, 1080, 1)]), [(2560, 1080)])

    def test_scaled_displays_and_duplicates(self):
        modes = [(2293, 960, 1.5), (3440, 1440, 1), (2560, 1080, 2)]
        self.assertEqual(wide_sizes(modes), [(3440, 1440), (5120, 2160)])

    def test_presets_scale_to_monitor(self):
        presets = wide_presets([(3440, 1440)])
        self.assertEqual([q[:2] for q in presets], [(1720, 720), (2560, 1080), (3440, 1440)])
        self.assertEqual(wide_presets([(2560, 1080)])[-1][:2], (2560, 1080))
        self.assertEqual(wide_presets([(3840, 1600)])[-1][:2], (3840, 1600))

    def test_even_dimensions_and_limit(self):
        modes = wide_presets(wide_sizes([(2301, 983, 1), (7680, 3200, 1)]))
        for w, h, bitrate in modes:
            self.assertTrue(w % 2 == h % 2 == 0)
            self.assertLessEqual(w, 5120)
            self.assertLessEqual(h, 2160)
            self.assertGreater(bitrate, 0)

    def test_rate_matches_fps_and_retains_standard_settings(self):
        standard = share['QUALITY'][1]
        self.assertEqual(standard, (1280, 720, 1800000))
        native = wide_presets([(3440, 1440)])[-1]
        self.assertEqual(target_rate(native, 30), 8200000)
        self.assertEqual(target_rate(native, 60), 12300000)

    def test_expiry_counts_down_and_stops_once(self):
        dialog = MagicMock(expires_at=600000000)
        tick = share['Share'].tick
        with patch.object(share['GLib'], 'get_monotonic_time', side_effect=[0, 599100000, 600000000]):
            self.assertTrue(tick(dialog))
            dialog.clock.set_text.assert_called_with('10:00 left')
            self.assertTrue(tick(dialog))
            dialog.clock.set_text.assert_called_with('0:01 left')
            self.assertFalse(tick(dialog))
            dialog.clock.set_text.assert_called_with('Expired')
            dialog.expire.assert_called_once_with()
