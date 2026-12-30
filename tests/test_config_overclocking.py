"""Protocol fixtures based on LACT v0.10.2. No access to system GPUs."""
import json
from copy import deepcopy
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'packages/infinity-config/root/usr/share/infinityos'))
import config_overclocking as oc

AMD = '1002:7550-148C:2406-0000:03:00.0'
NVIDIA = '10DE:2704-1462:5110-0000:09:00.0'
STATS = {'power': {'average': 0, 'current': 23, 'cap_current': 304, 'cap_default': 304,
                   'cap_min': 212, 'cap_max': 374},
         'temps': {'edge': {'current': 37}}, 'fan': {'speed_current': 0}}
INFO = {'drm_info': {'vram_clock_ratio': 2}}
SYSTEM = {'version': '0.10.2', 'amdgpu_overdrive_enabled': True}
RDNA = {'table': {'type': 'amd', 'value': {'kind': 'rdna', 'data': {
    'sclk_offset': 0, 'voltage_offset': 0, 'current_mclk_range': {'min': 97, 'max': 1259},
    'od_range': {'mclk': {'min': 97, 'max': 1500}, 'sclk_offset': {'min': -500, 'max': 1000},
                 'voltage_offset': {'min': -200, 'max': 0}}}}}}
OFFSET = {'0': {'current': 0, 'min': -500, 'max': 300}}
NV = {'table': {'type': 'nvidia', 'value': {
    'gpu_offsets': OFFSET, 'mem_offsets': OFFSET,
    'gpu_vf_curve': [{'index': 3, 'voltage': 900, 'base_freq': 2300, 'freq_offset': 0},
                     {'index': 7, 'voltage': 970, 'base_freq': 2500, 'freq_offset': 0}]}}}


def snapshot(device=AMD, config=None):
    config = config or {'fan_control_enabled': False}
    return oc.Snapshot(device, None, config,
                       oc.controls(device, SYSTEM, INFO, STATS, RDNA if device == AMD else NV, config),
                       '', STATS)


class CapabilityTests(unittest.TestCase):
    def test_device_specific_values(self):
        snap = snapshot()
        self.assertEqual(oc.readings(STATS), ('edge', (37, 0, None, 0)))
        self.assertEqual(snap.fields['max_memory_clock'].display(1259), '2518 MHz')
        self.assertEqual(snap.merge({'voltage_offset': -1})['voltage_offset'], -1)
        for edits in ({}, {'voltage_offset': -201}, {'voltage_offset': 1}, {'power_cap': True},
                      {'power_cap': None}, {'max_memory_clock': 2518}, {'unsupported': 0}):
            with self.assertRaises(ValueError):
                snap.merge(edits)
        self.assertFalse(oc.controls(AMD, {}, INFO, {}, RDNA, {}))
        self.assertFalse(oc.controls('ffff:1234', SYSTEM, INFO, STATS, RDNA, {}))
        self.assertEqual(oc.controls(AMD, {}, INFO, STATS, RDNA, {})['power_cap'].high, 304)

    def test_nvidia_preserves_other_states_and_sparse_curve(self):
        snap = snapshot(NVIDIA, {'mem_clock_offsets': {'2': 60}, 'other': {'preserve': True}})
        config = snap.merge({'vf:3': 2400, 'vf:7': 2400, 'mem_clock_offsets': 20})
        self.assertEqual(config['mem_clock_offsets'], {'2': 60, '0': 20})
        self.assertEqual(config['nvidia_gpu_vf_curve'], {
            '3': {'clockspeed_offset': 100, 'voltage': 900},
            '7': {'clockspeed_offset': -100, 'voltage': 970}})
        self.assertTrue(config['other']['preserve'])
        self.assertNotIn('0', snap.config['mem_clock_offsets'])
        with self.assertRaises(ValueError):
            snap.merge({'vf:3': 2800})
        with self.assertRaises(ValueError):
            snap.merge({'vf:3': 2400, 'gpu_clock_offsets': 100})
        self.assertEqual(snapshot(NVIDIA).merge({'gpu_clock_offsets': 25})['gpu_clock_offsets'], {'0': 25})

    def test_reset_only_selected_setting(self):
        snap = snapshot(AMD, {'voltage_offset': 0, 'power_cap': 304})
        self.assertEqual(snap.merge({'voltage_offset': None}), {'power_cap': 304})


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        server = socket.socket(socket.AF_UNIX)
        self.addCleanup(server.close)
        path = str(Path(directory.name) / 'lact.sock')
        server.bind(path)
        server.listen()
        self.time = 10
        self.client = oc.Client(path, clock=lambda: self.time)
        conn, _ = server.accept()
        self.data = {'list_devices': [{'id': AMD}], 'system_info': SYSTEM, 'list_profiles': {'auto_switch': False},
                     'device_info': INFO, 'device_clocks_info': deepcopy(RDNA), 'device_stats': STATS,
                     'get_gpu_config': None, 'set_gpu_config': 7, 'confirm_pending_config': None}
        self.calls = []
        self.bad = False

        def serve():
            with conn, conn.makefile('rb') as lines:
                for line in lines:
                    req = json.loads(line)
                    self.calls.append(req)
                    cmd = req['command']
                    if self.bad:
                        conn.sendall(b'bad json\n')
                        continue
                    if cmd == 'set_gpu_config':
                        self.old = self.data['get_gpu_config']
                        self.data['get_gpu_config'] = req['args']['config']
                    if cmd == 'confirm_pending_config' and req['args']['command'] == 'revert':
                        self.data['get_gpu_config'] = self.old
                    conn.sendall(json.dumps({'status': 'ok', 'data': self.data[cmd]}).encode() + b'\n')
        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 1)
        self.addCleanup(self.client.close)

    def test_discovery_and_confirm(self):
        self.assertEqual(self.client.devices(), {AMD: AMD})
        snap = self.client.snapshot(AMD)
        self.assertFalse(any(c['command'].startswith('set') for c in self.calls))
        trial = self.client.start(snap, {'voltage_offset': -10})
        self.data['device_clocks_info']['table']['value']['data']['voltage_offset'] = -10
        self.assertEqual(trial.deadline, 17)
        trial.finish(True)
        self.assertEqual(self.data['get_gpu_config'], {'fan_control_enabled': False, 'voltage_offset': -10})
        self.assertEqual([c['args'] for c in self.calls if c['command'] == 'confirm_pending_config'],
                         [{'command': 'confirm'}])
        with self.assertRaises(oc.Changed):
            trial.finish(True)

    def test_revert(self):
        trial = self.client.start(self.client.snapshot(AMD), {'power_cap': 280})
        trial.finish(False)
        self.assertIsNone(self.data['get_gpu_config'])

    def test_driver_ignored_clock_change(self):
        trial = self.client.start(self.client.snapshot(AMD), {'voltage_offset': -10})
        with self.assertRaises(oc.Changed):
            trial.finish(True)
        self.assertFalse(any(c['command'] == 'confirm_pending_config' for c in self.calls))

    def test_expired_trial_does_not_confirm_someone_else(self):
        trial = self.client.start(self.client.snapshot(AMD), {'power_cap': 280})
        self.time = 20
        with self.assertRaises(oc.Changed):
            trial.finish(True)
        self.assertFalse(any(c['command'] == 'confirm_pending_config' for c in self.calls))

    def test_lost_ownership(self):
        trial = self.client.start(self.client.snapshot(AMD), {'power_cap': 280})
        self.data['get_gpu_config'] = {'power_cap': 285}
        with self.assertRaises(oc.Changed):
            trial.finish(False)
        self.assertFalse(any(c['command'] == 'confirm_pending_config' for c in self.calls))

    def test_conflict_and_unavailable_profile(self):
        snap = self.client.snapshot(AMD)
        self.data['list_profiles']['current_profile'] = 'another'
        with self.assertRaises(oc.Changed):
            self.client.start(snap, {'power_cap': 250})
        self.data['list_profiles']['auto_switch'] = True
        self.assertFalse(self.client.snapshot(AMD).fields)
        self.assertFalse(any(c['command'] == 'set_gpu_config' for c in self.calls))

    def test_unrecognized_version_and_malformed_reply(self):
        self.data['system_info'] = {'version': '0.8.0'}
        self.assertFalse(self.client.snapshot(AMD).fields)
        self.bad = True
        with self.assertRaises(ValueError):
            self.client.devices()


if __name__ == '__main__':
    unittest.main()
