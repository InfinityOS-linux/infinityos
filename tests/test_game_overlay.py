# SPDX-License-Identifier: GPL-3.0-or-later
"""Overlay tests run with synthetic devices and a private home directory."""
import importlib.util
import os
import json
from pathlib import Path
import runpy
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'packages/game-overlay'
profiles = runpy.run_path(str(ROOT / 'profiles.py'))
sensors = runpy.run_path(str(ROOT / 'sensors.py'))


class OverlayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, data=''):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)
        return path

    def test_sensor_units_and_gaps(self):
        self.write('proc/stat', 'cpu 10 0 0 90 0 0 0 0 20 0')
        self.write('proc/meminfo', 'MemAvailable: 524288 kB\nMemTotal: 1048576 kB')
        self.write('proc/cpuinfo', 'model name : Processor A\ncpu MHz : 4200.00')
        self.write('sys/class/hwmon/hwmon0/name', 'k10temp')
        self.write('sys/class/hwmon/hwmon0/temp1_input', '55500')
        card = Path('sys/class/drm/card1/device')
        for field, value in {'vendor': '0x1002', 'gpu_busy_percent': '65',
                             'mem_info_vram_used': str(2**30), 'pp_dpm_sclk': '1: 2250Mhz *',
                             'hwmon/hwmon3/power1_average': '150000000'}.items():
            self.write(card / field, value)
        worker = sensors['Sensors'](self.root)
        self.assertIsNone(worker.sample()['cpu'])
        self.write('proc/stat', 'cpu 20 0 0 120 0 0 0 0 30 0')
        data = worker.sample()
        for field, expected in dict(cpu=25, cpuTemp=55.5, cpuClock=4200, gpu=65, gpuClock=2250,
                                    gpuWatts=150, ram=.5, vram=1, gpuTemp=None).items():
            self.assertEqual(data[field], expected, field)

    def test_nested_proton_game(self):
        for pid, name in [(101, 'gamescope'), (102, 'python3')]:
            self.write(f'{pid}/cmdline', name)
            (self.root / str(pid) / 'exe').symlink_to('/usr/bin/' + name)
        self.assertIsNone(profiles['executable'](101, self.root))
        self.write('101/task/101/children', '102')
        self.write('102/cmdline', 'python3\0/Steam/proton\0waitforexitandrun\0C:\\Games\\Race.exe\0')
        self.assertEqual(profiles['executable'](101, self.root), 'Race.exe')

    def test_native_gamescope_command(self):
        self.write("101/cmdline", "gamescope\0--\0mangohud\0Race\0")
        self.write("101/task/101/children", "102")
        self.write("102/cmdline", "Race\0")
        (self.root / "101/exe").symlink_to("/usr/bin/gamescope")
        (self.root / "102/exe").symlink_to("/games/Race")
        self.assertEqual(profiles["executable"](101, self.root), "Race")

    def test_conflicts_and_settings(self):
        for match in ['Race.exe', ['Other', '/games/Race.exe']]:
            with self.assertRaises(ValueError):
                profiles['profile_for']({'profile': [{'active_in': match}]}, 'Race.exe')
        for key, value in [('model', 'unknown'), ('multiplier', True), ('flow_scale', .2),
                           ('transfer_function', 'pq')]:
            with self.assertRaises(ValueError):
                profiles['validate']({**profiles['DEFAULTS'], key: value})

    @unittest.skipUnless(importlib.util.find_spec('tomlkit'), 'needs python3-tomlkit')
    def test_profile_requires_install_and_preserves_other_games(self):
        inspect = profiles['inspect']
        env = dict(HOME=str(self.root), XDG_DATA_DIRS=str(self.root))
        with patch.dict(os.environ, env, clear=True), patch.dict(inspect.__globals__, executable=lambda _: 'Race.exe'):
            self.assertNotIn('settings', inspect(101))
            self.write('.local/share/Steam/steamapps/libraryfolders.vdf', f'"path" "{self.root}/library"')
            dll = self.write('library/steamapps/common/Lossless Scaling/lsfg-vk.dll', 'fixture')
            self.assertEqual(inspect(101)['settings'], profiles['DEFAULTS'])
            manifest = self.write('vulkan/implicit_layer.d/VkLayer_LSFGVK_frame_generation.json')
            self.assertFalse(inspect(101)['layer'])
            manifest.write_text(json.dumps({'layer': {'name': 'VK_LAYER_LSFGVK_frame_generation',
                                                     'library_path': './liblsfg.so'}}))
            self.assertFalse(inspect(101)['layer'])
            self.write('vulkan/implicit_layer.d/liblsfg.so', 'fixture')
            for custom in [dll.parent, dll.with_name('LosslessScaling.dll'), dll]:
                self.assertEqual(profiles['installed']({'global': {'dll': str(custom)}}, self.root), (dll, True))
            path = self.write('.config/lsfg-vk/conf.toml', profiles['config_text'](self.root / 'missing')
                              + '\n# user entry\n[[profile]]\nname="Original"\nactive_in="Other.exe"\n')
            info = inspect(101)
            info['enabled'] = True
            info['settings'].update(flow_scale=1, color_space='hdr10', transfer_function='pq')
            saved = inspect(101, info)
            self.assertTrue(saved['enabled'])
            self.assertIn('# user entry', path.read_text())
            entries = tomllib.loads(path.read_text())['profile']
            self.assertEqual(entries[0], {'name': 'Original', 'active_in': 'Other.exe'})
            self.assertIsInstance(entries[1]['flow_scale'], float)
            self.assertEqual(entries[1]['active_in'], ['Race.exe'])
            with self.assertRaisesRegex(ValueError, 'changed'):
                inspect(101, info)
            saved['enabled'] = False
            self.assertFalse(inspect(101, saved)['enabled'])
            self.assertEqual(len(tomllib.loads(path.read_text())['profile']), 2)

    def test_defaults_without_a_game_or_layer_never_enable_all_games(self):
        inspect = profiles['inspect']
        self.write('.local/share/Steam/steamapps/common/Lossless Scaling/lsfg-vk.dll', 'fixture')
        with patch.dict(os.environ, {'HOME': str(self.root), 'XDG_DATA_DIRS': str(self.root)}, clear=True):
            info = inspect(0)
            self.assertTrue(info['steam'])
            self.assertIsNone(info['game'])
            self.assertFalse(info['layer'])
            info['enabled'] = True
            with self.assertRaisesRegex(ValueError, 'Select a game'):
                inspect(0, info)
            info['enabled'] = False
            info['settings']['multiplier'] = 3
            self.assertEqual(inspect(0, info)['settings']['multiplier'], 3)
            self.assertFalse((self.root / '.config/lsfg-vk/conf.toml').exists())
            with self.assertRaisesRegex(ValueError, 'changed'):
                inspect(0, info)
            with patch.dict(inspect.__globals__, executable=lambda pid: 'Race.exe' if pid else None):
                new = inspect(101)
                self.assertEqual(new['settings']['multiplier'], 3)
                self.assertFalse(new['enabled'])
                with self.assertRaisesRegex(ValueError, 'changed'):
                    inspect(101, inspect(0))

    @unittest.skipUnless(importlib.util.find_spec('tomlkit'), 'needs python3-tomlkit')
    def test_profile_can_be_staged_before_vulkan_layer_is_available(self):
        inspect = profiles['inspect']
        dll = self.write('.local/share/Steam/steamapps/common/Lossless Scaling/lsfg-vk.dll', 'fixture')
        with patch.dict(os.environ, {'HOME': str(self.root), 'XDG_DATA_DIRS': str(self.root)}, clear=True), \
                patch.dict(inspect.__globals__, executable=lambda pid: 'Race.exe' if pid else None):
            info = inspect(101)
            self.assertFalse(info['layer'])
            info['settings']['multiplier'] = 4
            self.assertEqual(inspect(101, info)['settings']['multiplier'], 4)
            defaults = inspect(0)
            defaults['settings']['multiplier'] = 3
            inspect(0, defaults)
            self.assertEqual(inspect(101)['settings']['multiplier'], 4)
            self.write('.config/vulkan/implicit_layer.d/lsfg.json', json.dumps({'layer': {
                'name': 'VK_LAYER_LSFGVK_frame_generation', 'library_path': 'liblsfg.so'}}))
            self.assertTrue(inspect(101)['layer'])
            old = inspect(101)
            dll.unlink()
            with self.assertRaisesRegex(ValueError, 'installation changed'):
                inspect(101, old)


class RecordingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            with patch.object(sys, 'path', list(sys.path)):
                cls.module = runpy.run_path(str(ROOT / 'record.py'))
        except (ImportError, ValueError) as error:
            raise unittest.SkipTest('needs GStreamer introspection') from error

    def test_invalid_encoder_and_container_never_start(self):
        for encoder, container in [('nvav1enc', 'mp4'), ('unsupported', 'mkv'), ('x264enc', 'bad')]:
            with self.assertRaises(ValueError):
                self.module['pipeline'](dict(encoder=encoder, container=container, fps=60, bitrate=10),
                                        'videotestsrc', '/dev/null', [])

    def test_audio_is_opt_in_and_tracks_remain_separate(self):
        devices = self.module['devices']
        with patch('subprocess.check_output', side_effect=[b'speakers\n', b'headset\n']) as process:
            self.assertEqual(devices({'mic': False, 'desktop': False}), [])
            process.assert_not_called()
            self.assertEqual(devices({'mic': True, 'desktop': True}), ['speakers.monitor', 'headset'])

    def test_window_capture_rejects_display_before_reading_media(self):
        recorder = self.module['Recorder'](dict(source='window'))
        from types import SimpleNamespace
        with patch.object(recorder, 'finish') as finish:
            recorder.selected(SimpleNamespace(source_type=1))
            finish.assert_called_once_with('Select a game window.')
        self.assertIsNone(recorder.stream)

    def test_native_odd_window_uses_even_dimensions(self):
        gst = self.module['Gst']
        if 'x264enc' not in self.module['available']():
            self.skipTest('needs an H.264 encoder')
        options = dict(encoder='x264enc', size='native', container='mkv', fps=60, bitrate=10)
        with tempfile.TemporaryDirectory() as tmp:
            src = 'videotestsrc num-buffers=12 ! video/x-raw,width=641,height=361,framerate=60/1 ! capssetter caps="video/x-raw,pixel-aspect-ratio=(fraction)0/1"'
            path = Path(tmp) / 'capture.mkv'
            pipe = self.module['pipeline'](options, src, path, [])
            try:
                pipe.set_state(gst.State.PLAYING)
                result = pipe.get_bus().timed_pop_filtered(10 * gst.SECOND, gst.MessageType.EOS | gst.MessageType.ERROR)
                self.assertIsNotNone(result)
                self.assertEqual(result.type, gst.MessageType.EOS)
                self.assertGreater(path.stat().st_size, 0)
            finally:
                pipe.set_state(gst.State.NULL)

    def test_native_resize_keeps_one_encoded_frame_size(self):
        gst = self.module['Gst']
        if 'x264enc' not in self.module['available']():
            self.skipTest('needs an H.264 encoder')
        source = ('videotestsrc num-buffers=12 ! video/x-raw,width=640,height=360,framerate=60/1 ! join. '
                  'videotestsrc num-buffers=12 ! video/x-raw,width=800,height=600,framerate=60/1 ! join. '
                  'concat name=join')
        options = dict(encoder='x264enc', size='native', container='mp4', fps=60, bitrate=10)
        with tempfile.TemporaryDirectory() as tmp:
            pipe = self.module['pipeline'](options, source, Path(tmp) / 'resize.mp4', [])
            sizes = set()

            def remember_size(pad, info):
                event = info.get_event()
                if event.type == gst.EventType.CAPS:
                    desc = event.parse_caps().get_structure(0)
                    sizes.add((desc.get_value('width'), desc.get_value('height')))
                return gst.PadProbeReturn.OK

            pipe.get_by_name('canvas').get_static_pad('src').add_probe(gst.PadProbeType.EVENT_DOWNSTREAM, remember_size)
            try:
                pipe.set_state(gst.State.PLAYING)
                result = pipe.get_bus().timed_pop_filtered(10 * gst.SECOND, gst.MessageType.EOS | gst.MessageType.ERROR)
                self.assertIsNotNone(result)
                self.assertEqual(result.type, gst.MessageType.EOS)
                self.assertEqual(sizes, {(640, 360)})
            finally:
                pipe.set_state(gst.State.NULL)
