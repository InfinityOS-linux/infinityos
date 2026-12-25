# SPDX-License-Identifier: GPL-3.0-or-later
"""Overlay tests run with synthetic devices and a private home directory."""
import importlib.util
import os
import json
from pathlib import Path
import runpy
import shutil
import subprocess
from types import SimpleNamespace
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


class GamepadTests(unittest.TestCase):
    def test_only_present_gamepads_with_credible_charge(self):
        up = SimpleNamespace(DeviceKind=SimpleNamespace(GAMING_INPUT=12), DeviceState=SimpleNamespace(CHARGING=1),
                             DeviceLevel=SimpleNamespace(NONE=1, CRITICAL=3, LOW=4, NORMAL=5, HIGH=6, FULL=7))

        def device(value, level=1, kind=12, present=True, charging=False):
            return SimpleNamespace(props=SimpleNamespace(percentage=value, battery_level=level, kind=kind,
                                                         is_present=present, state=int(charging)))
        devices = [device(15), device(75, charging=True), device(10, level=4), device(0, level=0),
                   device(42, kind=6), device(50, present=False), device(float('nan')), device(120)]
        self.assertEqual(sensors['controller_readings'](devices, up), [
            dict(label='15%', low=True, charging=False), dict(label='75%', low=False, charging=True),
            dict(label='Low', low=True, charging=False)])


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

    def test_game_only_never_falls_back_to_default_sources(self):
        devices = self.module['devices']
        options = dict(gameOnly=True, gamePid=42, gameToken='1/71/42/5/', mic=True, desktop=True)
        with patch.object(self.module['voice'], 'snapshot') as snapshot, patch('subprocess.check_output') as default:
            for stream in (None, dict(choices=[]), dict(token='1/72/42/5/'), dict(token='1/default/42/5/')):
                snapshot.return_value = dict(Game=stream)
                with self.assertRaises(ValueError):
                    devices(options)
            snapshot.return_value = dict(Game=dict(token=options['gameToken']))
            self.assertEqual(devices(options), [71])
            default.assert_not_called()

    def test_window_capture_rejects_display_before_reading_media(self):
        recorder = self.module['Recorder'](dict(source='window'))
        with patch.object(recorder, 'finish') as finish:
            recorder.selected(SimpleNamespace(source_type=1))
            finish.assert_called_once_with('Select a game window.')
        self.assertIsNone(recorder.stream)

    def test_replay_rolls_preserves_both_tracks_and_discards_unsaved_data(self):
        gst = self.module['Gst']
        if not (shutil.which('ffmpeg') and shutil.which('ffprobe') and
                all(gst.ElementFactory.find(name) for name in
                    ('splitmuxsink', 'x264enc', 'opusenc', 'matroskamux', 'h264parse'))):
            self.skipTest('needs FFmpeg and MKV replay plugins')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                self.module['pipeline'].__globals__, DEST=Path(tmp), emit=lambda **data: None):
            opts = dict(encoder='x264enc', size='native', container='mkv', fps=30, bitrate=5, replay=30)
            replay = self.module['Replay'](2)  # exercise eviction in a short capture
            source = ('videotestsrc num-buffers=176 ! '
                      'video/x-raw,width=160,height=96,framerate=30/1 ! identity')
            pipe = self.module['pipeline'](opts, source, replay.directory, ['', ''],
                                           'audiotestsrc num-buffers=270 wave=silence')
            bus = pipe.get_bus()
            messages = gst.MessageType
            try:
                pipe.set_state(gst.State.PLAYING)
                while True:
                    event = bus.timed_pop_filtered(10 * gst.SECOND, messages.EOS | messages.ERROR | messages.ELEMENT)
                    self.assertIsNotNone(event)
                    if event.type == messages.EOS:
                        break
                    if event.type == messages.ERROR:
                        self.fail(str(event.parse_error()))
                    replay.fragment(event.get_structure())
                    if replay.pending is None and replay.fragments and replay.fragments[-1][1] == 3 * gst.SECOND:
                        self.assertFalse((replay.directory / '0.mkv').exists())
                        replay.bookmark(3 * gst.SECOND, 'talk')
                        replay.save(4 * gst.SECOND)
            finally:
                pipe.set_state(gst.State.NULL)
                replay.close()
            self.assertFalse(replay.directory.exists())
            clip, = Path(tmp).iterdir()
            result = json.loads(subprocess.check_output([
                'ffprobe', '-v', 'error', '-of', 'json', '-show_entries',
                'stream=codec_name:format=duration:chapter=start_time:chapter_tags=title', str(clip)]))
            self.assertEqual(result['chapters'][0]['tags']['title'], 'Push-to-talk')
            self.assertAlmostEqual(float(result['chapters'][0]['start_time']), 1, delta=.01)
            self.assertEqual([s['codec_name'] for s in result['streams']], ['h264', 'opus', 'opus'])
            self.assertAlmostEqual(float(result['format']['duration']), 2, delta=.15)
            self.module['Replay'](30).close()
            self.assertEqual(list(Path(tmp).iterdir()), [clip])

    def test_bookmarks_use_clip_time_and_prefer_manual_marks(self):
        sec = self.module['Gst'].SECOND
        marks = [(0, 'mark'), (sec, 'chat'), (3 * sec, 'talk'), (3 * sec + sec // 2, 'mark'),
                 (4 * sec, 'mark')]
        self.assertEqual(self.module['chapters'](marks, sec, 4 * sec), [(0, 'chat'), (2500, 'mark')])

    def test_replay_settings(self):
        for seconds, container in [(999, 'mkv'), (30, 'mp4'), (True, 'mkv')]:
            options = dict(encoder='x264enc', size='native', container=container, fps=30, bitrate=5, replay=seconds)
            with self.assertRaisesRegex(ValueError, 'replay'):
                self.module['pipeline'](options, 'videotestsrc', '/dev/null', [])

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


class VoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('voice', ROOT / 'voice.py')
        cls.voice = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.voice)

    def setUp(self):
        self.data = {
            'clients': [{'index': 10, 'properties': {'pipewire.access.portal.app_id': 'dev.vencord.Vesktop'}}],
            'sources': [
                {'index': 1, 'name': 'headset', 'properties': {'media.class': 'Audio/Source'}},
                {'index': 2, 'name': 'headset.monitor', 'properties': {'device.class': 'monitor'}},
            ],
            'sink_inputs': [], 'source_outputs': [],
        }

    def test_quick_actions_reject_ambiguous_mics_and_changes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.voice, 'pactl') as pactl:
            with patch.object(self.voice, 'snapshot', return_value={'DiscordMic': {'ambiguous': True}}):
                self.assertIn('error', self.voice.quick(Path(tmp), 'discordMic'))
            before = {'DiscordMic': dict(token='old', mute=False)}
            after = {'DiscordMic': dict(token='new', mute=False)}
            with patch.object(self.voice, 'snapshot', side_effect=[before, after, after]):
                self.assertIn('error', self.voice.quick(Path(tmp), 'discordMic'))
            pactl.assert_not_called()
            self.assertIn('error', self.voice.quick(Path(tmp), 'toggleMute'))
            self.assertIn('error', self.voice.quick(Path(tmp), 'disconnectFromVoiceChannel'))

    def test_quick_discord_changes_only_one_verified_input(self):
        before = {'DiscordMic': dict(token='same', mute=False, index=123)}
        after = {'DiscordMic': dict(token='same', mute=True, index=123)}
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.voice, 'pactl') as pactl, patch.object(
                self.voice, 'snapshot', side_effect=[before, before, after]):
            self.assertIn('blocked', self.voice.quick(Path(tmp), 'discordMic')['message'])
            pactl.assert_called_once_with('set-source-output-mute', '123', '1')

    def stream(self, index, binary='Discord', source=None, client=None, **props):
        stream = {'index': index, 'client': client, 'mute': False, 'volume': {'L': {'value': 32768}},
                  'properties': {'object.serial': str(index), 'application.process.binary': binary, **props}}
        if source is not None:
            stream['source'] = source
        self.data['source_outputs' if source is not None else 'sink_inputs'].append(stream)
        return stream

    def test_route_only_the_selected_chat_stream_and_reject_recycled_outputs(self):
        self.data['sinks'] = [
            dict(index=2, description='Speakers', properties={'object.serial': '33', 'device.api': 'alsa'}),
            dict(index=3, description='Headset', properties={'object.serial': '55', 'device.api': 'bluez5'}),
            dict(index=5, description='Remote', properties={'object.serial': '12', 'device.api': 'raop'}),
        ]
        self.stream(11, 'Discord')['sink'] = 2
        self.stream(12, 'vesktop.bin')['sink'] = 2
        state = self.voice.streams(self.data, 0)
        discord = state['Discord']
        self.assertEqual([o['title'] for o in discord['outputs']], ['Speakers', 'Headset'])
        cmd = dict(op='output', slot='Discord', token=discord['token'], value='3/55')
        cmd['from'] = discord['output']
        with patch.object(self.voice, 'pactl') as pactl:
            self.voice.adjust(state, cmd)
            pactl.assert_called_once_with('move-sink-input', '11', '3')
            self.data['sinks'][1]['properties']['object.serial'] = '56'
            with self.assertRaises(ValueError):
                self.voice.adjust(self.voice.streams(self.data, 0), cmd)
            with self.assertRaises(ValueError):
                self.voice.adjust(state, dict(cmd, slot='Vesktop'))
            with self.assertRaises(ValueError):
                self.voice.adjust(state, {**cmd, 'from': '2/45'})
            self.assertEqual(pactl.call_count, 1)

    def test_delayed_route_confirmation_never_repeats_a_move(self):
        before = dict(Discord=dict(token='original', output='2/33'))
        after = dict(Discord=dict(token='original', output='3/55'))
        command = dict(op='output', slot='Discord', token='original', value='3/55')
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.voice, 'adjust') as move, patch.object(
                self.voice, 'snapshot', side_effect=[before, before, before, after]):
            result = self.voice.update(0, Path(tmp), command)
            self.assertNotIn('error', result)
            self.assertEqual(result['streams'], after)
            move.assert_called_once_with(before, command)

    def test_isolate_clients_game_and_monitors(self):
        self.stream(11, 'vesktop.bin', client='10', **{'application.process.id': '99'})
        self.stream(12, source=1)
        self.stream(13, source=2)
        self.stream(14, 'discord', source=1, **{'stream.capture.sink': 'true'})
        self.stream(15, 'chrome', **{'application.name': 'Discord'})
        self.stream(16, 'game', **{'application.process.id': '99'})
        self.stream(17, 'chrome', **{'pipewire.access.portal.app_id': 'org.other.App',
                                     'application.process.id': '99'})
        self.stream(18, 'electron', source=1, client='10')
        result = self.voice.streams(self.data, 99)
        self.assertEqual({k: v['index'] for k, v in result.items()},
                         {'Vesktop': 11, 'DiscordMic': 12, 'Game': 16, 'VesktopMic': 18})
        self.assertEqual(result['Game']['volume'], 50)
        self.assertNotIn('Game', self.voice.streams(self.data, 0))

    def test_only_the_verified_stream_is_written(self):
        mic = self.stream(21, source=1)
        self.stream(22, 'vesktop')
        state = self.voice.streams(self.data, 0)
        block = dict(slot='DiscordMic', op='mute', token=state['DiscordMic']['token'], value=True)
        volume = dict(slot='Vesktop', op='volume', token=state['Vesktop']['token'], value=79)
        with patch.object(self.voice, 'pactl') as run:
            self.voice.adjust(state, block)
            run.assert_called_once_with('set-source-output-mute', '21', '1')
            run.reset_mock()
            self.voice.adjust(state, volume)
            run.assert_called_once_with('set-sink-input-volume', '22', '79%')
            run.reset_mock()
            for bad in [dict(volume, value=101), dict(volume, value=-1), dict(volume, value=True),
                        dict(block, op='volume', value=10), dict(block, slot='Vesktop'), dict(block, value='toggle')]:
                with self.assertRaises(ValueError):
                    self.voice.adjust(state, bad)
            mic['properties']['object.serial'] = '1001'
            with self.assertRaises(ValueError):
                self.voice.adjust(self.voice.streams(self.data, 0), block)
            self.stream(23, source=1)
            ambiguous = self.voice.streams(self.data, 0)
            self.assertTrue(ambiguous['DiscordMic']['ambiguous'])
            with self.assertRaises(ValueError):
                self.voice.adjust(ambiguous, block)
            run.assert_not_called()

    def test_observed_state_wins_over_requested_state(self):
        self.stream(11, source=1)
        state = self.voice.streams(self.data, 0)
        block = dict(slot='DiscordMic', op='mute', token=state['DiscordMic']['token'], value=True)
        with tempfile.TemporaryDirectory() as runtime, patch.object(self.voice, 'pactl'), \
                patch.object(self.voice, 'snapshot', return_value=state):
            result = self.voice.update(0, Path(runtime), block)
            self.assertIn('error', result)
            self.assertFalse(result['streams']['DiscordMic']['mute'])

    def test_vesktop_socket_protocol_and_no_retries(self):
        import socket
        import threading
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as server, \
                patch.object(self.voice, 'snapshot', side_effect=OSError):
            root = Path(tmp)
            path = root / 'app/dev.vencord.Vesktop/vesktop.sock'
            path.parent.mkdir(parents=True)
            server.bind(str(path))
            server.listen()
            server.settimeout(1)
            token = self.voice.endpoint(root)[1]
            received = []

            def answer():
                for reply in [b'ok\n', b'error: unsupported\n', b'']:
                    conn, _ = server.accept()
                    with conn:
                        received.append(conn.recv(128))
                        conn.sendall(reply)

            thread = threading.Thread(target=answer)
            thread.start()
            for action in ['toggleMute', 'toggleDeafen', 'disconnectFromVoiceChannel', 'toggleCamera']:
                command = dict(op='shortcut', token=token, value=action)
                result = self.voice.update(0, root, command)
                self.assertTrue(result['offline'])
                self.assertEqual('error' in result, action != 'toggleMute')
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(received, [b'run-shortcut toggleMute\n', b'run-shortcut toggleDeafen\n',
                                        b'run-shortcut disconnectFromVoiceChannel\n'])
            with socket.socket(socket.AF_UNIX) as other:
                other.bind(str(root / 'vesktop.sock'))
                self.assertEqual(self.voice.endpoint(root), (None, None))
                path.unlink()
                self.assertEqual(self.voice.endpoint(root)[0], root / 'vesktop.sock')
                with patch.object(self.voice, 'shortcut') as send:
                    self.voice.update(0, root, dict(op='shortcut', token=token, value='toggleMute'))
                    send.assert_not_called()

    def test_multi_playback_targets_survive_reordering_but_not_replacement(self):
        self.stream(31)
        self.stream(32)
        state = self.voice.streams(self.data, 0)
        choices = state['Discord']['choices']
        change = dict(slot='Discord', op='volume', token=choices[1]['token'], value=45)
        self.data['sink_inputs'].reverse()
        with patch.object(self.voice, 'pactl') as run:
            self.voice.adjust(self.voice.streams(self.data, 0), change)
            run.assert_called_once_with('set-sink-input-volume', '32', '45%')
            self.data['sink_inputs'].pop(0)
            with self.assertRaises(ValueError):
                self.voice.adjust(self.voice.streams(self.data, 0), change)
            run.assert_called_once()


class VoiceSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(sys, 'path', list(sys.path)):
            cls.session = runpy.run_path(str(ROOT / 'voice_session.py'))['state'].__globals__

    def setUp(self):
        self.mic = dict(token='mic', index=5, mute=False)
        self.game = dict(token='game', index=7, levels=[65536, 32768], mute=False)
        self.state = {'DiscordMic': self.mic, 'Game': self.game}
        self.writes = []

        def adjust(state, command):
            self.assertEqual(self.session['target_stream'](state, command), self.mic)
            self.writes.append(command['value'])
            self.mic['mute'] = command['value']

        self.enterContext(patch.dict(self.session, state=lambda pid: self.state,
                                     adjust=adjust, status=lambda **msg: None))
        self.talk = self.session['Talk']('Discord', 'mic')
        self.duck = self.session['Duck'](500, 'game', 'Discord', 'chat')

    def test_release_on_pipe_close_and_timeout(self):
        for elapsed in [.4, 1.5]:
            with self.subTest(elapsed=elapsed), tempfile.TemporaryFile() as control:
                self.mic['mute'] = False
                self.writes.clear()
                control.write(b'press\n')
                control.seek(0)
                with patch('time.monotonic', side_effect=[10, 10 + elapsed]):
                    self.talk.run(control)
                self.assertEqual(self.writes, [True, False, True])
                self.assertFalse(self.talk.live)

    def test_short_taps_never_open_after_release(self):
        with tempfile.TemporaryFile() as control:
            control.write(b'press\nrelease\n')
            control.seek(0)
            self.talk.run(control)
        self.assertEqual(self.writes, [True])

    def test_no_unblock_on_replacement_or_ambiguity(self):
        self.talk.change(False)
        self.state['DiscordMic'] = dict(self.mic, token='replacement')
        with self.assertRaises(ValueError):
            self.talk.change(True)
        self.state['DiscordMic'] = dict(ambiguous=True, choices=[self.mic])
        with self.assertRaises(ValueError):
            self.talk.change(True)
        self.assertEqual(self.writes, [True])

    def test_can_still_block_original_when_second_input_appears(self):
        self.talk.change(False)
        self.talk.change(True)
        new = dict(token='new', index=6, mute=False)
        self.state['DiscordMic'] = dict(ambiguous=True, choices=[new, self.mic])
        self.talk.change(False)
        self.assertTrue(self.mic['mute'])
        self.assertFalse(new['mute'])

    def test_auto_mix_preserves_balance_and_restores_exact_levels(self):
        def set_level(action, index, *levels):
            self.assertEqual((action, index), ('set-sink-input-volume', '7'))
            self.game['levels'] = list(map(int, levels))

        with patch.dict(self.session, pactl=set_level):
            self.duck.change(self.game, True)
            self.assertEqual(self.game['levels'], [49152, 24576])
            self.duck.restore()
            self.assertEqual(self.game['levels'], [65536, 32768])

    def test_manual_changes_and_replacements_win(self):
        for field in [dict(levels=[11000, 11000]), dict(token='new')]:
            with self.subTest(field=field), patch.dict(self.session, pactl=lambda *args: self.writes.append(args)):
                self.duck.change(self.game, True)
                self.state['Game'] = dict(self.game, **field)
                with self.assertRaises(ValueError):
                    self.duck.restore()
                self.assertEqual(len(self.writes), 1)
                self.writes.clear()

    def test_no_fallback_to_default_microphone(self):
        self.state['Discord'] = dict(token='chat', monitor='headset', index=6)
        with patch('subprocess.Popen') as spawn, self.assertRaises(ValueError):
            self.duck.run(None)
        spawn.assert_not_called()


class ClipsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.clips = runpy.run_path(str(ROOT / 'clips.py'))['listing'].__globals__
        except ImportError as error:
            raise unittest.SkipTest('needs GLib introspection') from error

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(self.clips, DEST=self.folder))
        self.name = 'Replay 2026-12-25 11-22-33 tmpa1b2c3d4.mkv'

    def test_gallery_skips_links_partials_empty_and_unrelated_files(self):
        for name in ['private.mp4', self.name + '.part', 'notes.txt']:
            (self.folder / name).write_bytes(b'test')
        (self.folder / self.name).symlink_to(self.folder / 'private.mp4')
        (self.folder / 'Game 2026-12-25 11-33-45 abcdefgh.mp4').touch()
        self.assertFalse(self.clips['listing'](0)['items'])
        self.assertIn('error', self.clips['resolve']('../' + self.name, 'bogus'))

    def test_play_rechecks_clip_after_replacement(self):
        path = self.folder / self.name
        path.write_bytes(b'clip')
        token = self.clips['inspect'](path)['token']
        self.assertEqual(self.clips['resolve'](self.name, token)['uri'], path.as_uri())
        path.write_bytes(b'new clip')
        self.assertIn('error', self.clips['resolve'](self.name, token))

    def test_newest_first_and_preview_only_current_page(self):
        for i in range(6):
            path = self.folder / f'Game 2026-12-25 11-22-0{i} abcd1234.mp4'
            path.write_bytes(b'clip')
            os.utime(path, (i, i))
        seen = []
        with patch.dict(self.clips, preview=seen.append):
            page = self.clips['listing'](0)
            self.assertEqual(page['count'], 6)
            self.assertEqual(page['items'][0]['clock'], '11:22:05')
            self.assertEqual(len(seen), 4)
            self.assertEqual(len(self.clips['listing'](99)['items']), 2)


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.presses = runpy.run_path(str(ROOT / 'controller.py'))['Presses']()

    def test_require_neutral_then_one_activation_per_press(self):
        step = self.presses.step
        self.assertIsNone(step({'accept'}, 0))
        self.assertIsNone(step(set(), .1))
        self.assertEqual(step({'accept'}, .2), 'accept')
        self.assertIsNone(step({'accept'}, 2))
        self.assertIsNone(step({'accept', 'back'}, 3))
        self.assertIsNone(step({'back'}, 4))
        step(set(), 5)
        self.assertEqual(step({'back'}, 5.1), 'back')

    def test_direction_repeat_delay(self):
        step = self.presses.step
        step(set(), 0)
        self.assertEqual(step({'down'}, .1), 'down')
        self.assertIsNone(step({'down'}, .4))
        self.assertEqual(step({'down'}, .51), 'down')
        self.assertIsNone(step({'down'}, .6))
        self.assertEqual(step({'down'}, .7), 'down')


class MixTests(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, 'path', list(sys.path)):
            self.mix = runpy.run_path(str(ROOT / 'mix.py'))['handle'].__globals__
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=str(self.folder)))
        self.game = self.enterContext(patch.object(self.mix['profiles'], 'executable', return_value='Race.exe'))
        self.streams = {'Game': dict(volume=60, token='g', mute=False),
                        'Discord': dict(volume=85, token='d', mute=True),
                        'DiscordMic': dict(volume=40, token='m', mute=True)}
        self.enterContext(patch.object(self.mix['voice'], 'snapshot', return_value=self.streams))
        self.writes = self.enterContext(patch.object(self.mix['voice'], 'adjust', side_effect=self.adjust))

    def adjust(self, state, command):
        self.assertEqual(command['op'], 'volume')
        self.assertIn(command['slot'], ('Game', 'Discord'))
        self.mix['voice'].target_stream(state, command)['volume'] = command['value']

    def run_mix(self, action, saved=None, client='Discord'):
        return self.mix['handle'](91, client, dict(action=action, game='Race.exe', saved=saved,
                                                   Game='g', Discord='d'))

    def test_save_apply_clear_and_scope(self):
        saved = self.run_mix('save')['saved']
        self.assertEqual(saved, [60, 85])
        self.assertEqual(json.loads(next(self.folder.rglob('*.json')).read_text()), saved)
        self.assertIsNone(self.run_mix('read', client='Vesktop')['saved'])
        self.game.return_value = 'Another.exe'
        self.assertIsNone(self.run_mix('read')['saved'])
        self.game.return_value = 'Race.exe'
        self.writes.assert_not_called()
        self.streams['Game']['volume'] = 13
        self.streams['Discord']['volume'] = 45
        self.run_mix('apply', saved)
        self.assertEqual(self.streams['Game']['volume'], 60)
        self.assertEqual(self.streams['Discord']['volume'], 85)
        self.assertTrue(self.streams['Discord']['mute'])
        self.assertTrue(self.streams['DiscordMic']['mute'])
        self.run_mix('forget', saved)
        self.assertIsNone(self.run_mix('read')['saved'])

    def test_stale_profile_or_stream_refused_before_any_write(self):
        saved = self.run_mix('save')['saved']
        self.streams['Game']['volume'] = 0
        with self.assertRaises(ValueError):
            self.run_mix('apply', [60, 80])
        self.streams['Discord']['token'] = 'new'
        with self.assertRaises(ValueError):
            self.run_mix('apply', saved)
        self.writes.assert_not_called()

    def test_lost_second_stream_rolls_back_first(self):
        saved = self.run_mix('save')['saved']
        self.streams['Game']['volume'] = 20
        self.streams['Discord']['volume'] = 30

        def replace(state, command):
            self.adjust(state, command)
            self.streams['Discord']['token'] = 'new'

        self.writes.side_effect = replace
        with self.assertRaisesRegex(ValueError, 'both playback'):
            self.run_mix('apply', saved)
        self.assertEqual(self.streams['Game']['volume'], 20)
        self.assertEqual(self.streams['Discord']['volume'], 30)

    def test_disallow_invalid_values_or_missing_game(self):
        for bad in ([True, 20], [110, 30], [-1, 0], [30], 'loud', None):
            with self.assertRaises(ValueError):
                self.mix['levels'](bad)
        self.game.return_value = None
        with self.assertRaises(ValueError):
            self.run_mix('save')
        self.writes.assert_not_called()

    def test_undo_skips_changes_and_replaced_streams(self):
        saved = self.run_mix('save')['saved']
        self.streams['Game']['volume'] = 10
        self.streams['Discord']['volume'] = 15
        undo = self.run_mix('apply', saved)['undo']
        self.streams['Discord']['volume'] = 33
        self.mix['handle'](91, 'Discord', dict(action='undo', game='Race.exe', saved=saved,
                                               Game='g', Discord='d', undo=undo))
        self.assertEqual(self.streams['Game']['volume'], 10)
        self.assertEqual(self.streams['Discord']['volume'], 33)
        self.streams['Game'].update(token='new', volume=60)
        self.writes.reset_mock()
        self.mix['handle'](91, 'Discord', dict(action='undo', game='Race.exe', saved=saved,
                                               Game='new', Discord='d', undo=undo))
        self.writes.assert_not_called()

    def test_music_is_opt_in_and_disconnected_player_cannot_retarget(self):
        player = dict(app='Player', owner=':1.55', level=.45)
        command = dict(action='save', game='Race.exe', Game='g', Discord='d', player=player, includeMusic=True)
        music = self.mix['music']
        with patch.object(music, 'read', return_value=player) as read:
            result = self.mix['handle'](91, 'Discord', command)
            self.assertEqual(result['music'], dict(app='Player', level=.45))
            self.assertNotIn(':1.55', next(self.folder.rglob('*.json')).read_text())
            self.streams['Game']['volume'] = 30
            read.side_effect = ValueError('Music player changed.')
            command.update(action='apply', saved=result['saved'], music=result['music'])
            with self.assertRaises(ValueError):
                self.mix['handle'](91, 'Discord', command)
            self.writes.assert_not_called()
            command.update(includeMusic=False)
            self.mix['handle'](91, 'Discord', command)
            self.assertEqual(self.streams['Game']['volume'], 60)


class ObsTests(unittest.TestCase):
    def setUp(self):
        self.obs = runpy.run_path(str(ROOT / 'obs.py'))
        self.sent = []
        self.active = False
        self.wrong = False

    def send(self, line):
        self.sent.append(json.loads(line)['d'])

    def recv(self, timeout):
        data = dict(self.sent[-1], responseData=dict(outputActive=self.active), requestStatus=dict(result=True))
        if self.wrong:
            data['requestId'] = 'mismatch'
        return json.dumps(dict(op=7, d=data))

    def test_save_requires_active_buffer_and_matching_response(self):
        self.assertFalse(self.obs['status'](self, True)['saved'])
        self.assertEqual(len(self.sent), 1)
        self.active = True
        self.assertTrue(self.obs['status'](self, True)['saved'])
        self.assertEqual([r['requestType'] for r in self.sent],
                         ['GetReplayBufferStatus', 'GetReplayBufferStatus', 'SaveReplayBuffer'])
        self.wrong = True
        with self.assertRaises(ValueError):
            self.obs['status'](self, True)
        self.assertEqual(self.sent[-1]['requestType'], 'GetReplayBufferStatus')

    def test_no_unauthenticated_connection(self):
        with patch.object(self, 'recv', return_value='{"op":0,"d":{"rpcVersion":1}}'):
            with self.assertRaises((ValueError, KeyError)):
                self.obs['identify'](self, 'example')
        self.assertFalse(self.sent)
