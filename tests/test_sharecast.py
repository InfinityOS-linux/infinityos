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


class ShareScreenTests(unittest.TestCase):
    def test_screen_selection_after_audio_setup_connects_only_approved_viewers(self):
        # Exercise the actual initializer so instance data cannot mask the portal callback.
        Share = share['Share']
        with patch.object(Share, 'watch_monitors'), patch.object(Share, 'refresh_audio'):
            dialog = Share()
        dialog.audio_ready({'desktop': [('Speakers', 'speakers.monitor')], 'mic': []})
        dialog.mode = share['SCREEN']
        dialog.viewers = {key: dict(approved=False, row=MagicMock(), approve=MagicMock(), deny=MagicMock())
                          for key in ('first', 'second', 'pending')}
        dialog.update = MagicMock()
        dialog.connect = MagicMock()
        dialog.send = MagicMock()
        capture = MagicMock()
        with patch('threading.Thread') as thread, \
                patch.dict(Share.pick.__globals__, start_portal_capture=MagicMock(return_value=capture)), \
                patch.object(share['GLib'], 'idle_add') as idle:
            dialog.approve('first')
            dialog.approve('second')
            thread.assert_called_once_with(target=dialog.pick, daemon=True)
            dialog.connect.assert_not_called()
            thread.call_args.kwargs['target']()
            callback, session = idle.call_args.args
            callback(session)
        self.assertIs(dialog.capture, capture)
        self.assertFalse(dialog.picking)
        self.assertEqual([call.args for call in dialog.connect.call_args_list], [('first',), ('second',)])

    def test_screen_returned_after_stop_is_released_without_connecting(self):
        Share = share['Share']
        dialog = Share.__new__(Share)
        dialog.done = True
        capture = MagicMock()
        close = MagicMock()
        with patch.dict(Share.pick.__globals__, start_portal_capture=MagicMock(return_value=capture),
                        close_portal_capture=close), \
                patch.object(share['GLib'], 'idle_add', side_effect=lambda fn, arg: fn(arg)):
            dialog.pick()
        close.assert_called_once_with(capture)


class ShareAudioTests(unittest.TestCase):
    def test_device_roles_and_default_order(self):
        def node(name, role):
            return {'name': name, 'properties': {'media.class': role}}

        sinks = [node(name, 'Audio/Sink') for name in ('speakers', 'headset', 'auto_null')]
        sources = [node('speakers.monitor', 'Audio/Sink'), node('other.monitor', 'Audio/Source'),
                   node('mic', 'Audio/Source'), node('usb', 'Audio/Source/Virtual')]
        info = {'default_sink_name': 'headset', 'default_source_name': 'usb'}
        devices = share['audio_devices'](info, sinks, sources)
        self.assertEqual(devices['mic'], [('usb', 'usb'), ('mic', 'mic')])
        self.assertEqual(devices['desktop'], [('headset', 'headset.monitor'),
                                              ('speakers', 'speakers.monitor')])

    def test_missing_server_leaves_video_available(self):
        with patch('subprocess.check_output', side_effect=FileNotFoundError):
            self.assertEqual(share['discover_audio'](), {'desktop': [], 'mic': []})

    def test_streams_are_opt_in_and_isolated_from_files(self):
        dialog = MagicMock()
        dialog.inputs = {'desktop': MagicMock(), 'mic': MagicMock()}
        has_track = share['Share'].has_track
        for mode in (share['SCREEN'], share['CAMERA']):
            dialog.kind.get_active.return_value = mode
            for desktop, mic in ((False, False), (True, False), (False, True), (True, True)):
                dialog.inputs['desktop'].get_active.return_value = desktop
                dialog.inputs['mic'].get_active.return_value = mic
                self.assertEqual(has_track(dialog), desktop or mic)
        dialog.kind.get_active.return_value = share['FILE']
        dialog.has_audio = False
        self.assertFalse(has_track(dialog))
        dialog.has_audio = True
        self.assertTrue(has_track(dialog))

    def test_no_capture_before_connection_or_for_unselected_inputs(self):
        dialog, row = MagicMock(), MagicMock()
        dialog.done = False
        dialog.allowed = {'desktop': 'usb.monitor'}
        change = share['Share'].input_changed
        dialog.options.get_visible.return_value = True
        change(dialog, row, None, 'desktop')
        dialog.options.get_visible.return_value = False
        change(dialog, row, None, 'mic')
        dialog.source.set_input.assert_not_called()
        source = dialog.source
        dialog.source = None
        change(dialog, row, None, 'desktop')
        source.set_input.assert_not_called()
        dialog.source = source
        row.get_active.return_value = True
        change(dialog, row, None, 'desktop')
        source.set_input.assert_called_once_with('desktop', 'usb.monitor')
        row.get_active.return_value = False
        change(dialog, row, None, 'desktop')
        source.set_input.assert_called_with('desktop', None)

    def test_single_track_and_no_devices_in_file_pipeline(self):
        pipeline = share['audio_pipeline']
        self.assertEqual(pipeline(False, False), '')
        self.assertEqual(pipeline(False, True), '')
        self.assertIn('decoder.', pipeline(True, True))
        self.assertNotIn('audiomixer', pipeline(True, True))
        self.assertEqual(pipeline(True, False).count('opusenc'), 1)
        self.assertNotIn('decoder.', pipeline(True, False))

    def test_disconnected_input_does_not_stop_session(self):
        source, message, stop = MagicMock(), MagicMock(), MagicMock()
        mic, desktop = MagicMock(), MagicMock()
        source.branches = {'mic': (mic, MagicMock()), 'desktop': (desktop, MagicMock())}
        message.src.has_as_ancestor.side_effect = lambda parent: parent == desktop
        share['Source'].error(source, None, message, stop)
        source.set_input.assert_called_once_with('desktop', None)
        source.audio_failed.assert_called_once_with('desktop')
        stop.assert_not_called()
