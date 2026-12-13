"""Cached results must reflect a completed offline transaction before network I/O."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater'
sys.path.insert(0, str(SOURCE))
spec = importlib.util.spec_from_file_location('post_reboot_checker', SOURCE / 'checker.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class PostRebootTests(unittest.TestCase):
    def test_damaged_cache_never_reaches_update_cards_or_install_actions(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'updates.json'
            seed = {**checker.empty_state(), 'boot_id': checker.boot_id()}
            for invalid in (None, [], {'updates': [None]}, {'updates': [{'kind': 'RPM'}]},
                            {'updates': None}, {'release': []}, {'checked_at': 'invalid'},
                            {'errors': [None]}, {'release': {'version': '2.1', 'supported': True}}):
                value = {**seed, **invalid} if isinstance(invalid, dict) else invalid
                with self.subTest(value=value):
                    checker.save_state(value, path)
                    self.assertEqual(checker.read_state(path), checker.empty_state())
            checker.save_state(seed, path)
            with self.assertRaises(TypeError):
                checker.save_state({'bad': object()}, path)
            self.assertEqual(json.loads(path.read_text()), seed)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_login_discards_previous_boot_and_legacy_results_until_check_finishes(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary) / 'updates.json'
            checked = checker.datetime.now(checker.timezone.utc).isoformat()
            cached = {'checked_at': checked, 'updates': [{'kind': 'Flatpak user'}, {'kind': 'RPM'}],
                      'release': {'version': '2.1'}, 'errors': []}
            fresh = {**cached, 'boot_id': checker.boot_id(), 'release': None, 'updates': [{'kind': 'RPM', 'name': 'demo', 'source': 'test', 'version': '2'}]}
            def check(_report):
                self.assertEqual(checker.read_state(cache), checker.empty_state())
                return fresh
            for stamp in ({}, {'boot_id': 'previous-boot'}):
                with self.subTest(stamp=stamp), patch.object(checker, 'state_path', return_value=cache), \
                     patch.object(checker, 'check_updates', side_effect=check) as scan:
                    checker.save_state({**cached, **stamp}, cache)
                    self.assertEqual(checker.read_state(cache), checker.empty_state())
                    self.assertEqual(checker.refresh_state(), fresh)
                    self.assertEqual(checker.refresh_state(), fresh)
                    scan.assert_called_once()

    def test_cached_list_is_reconciled_before_display_without_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            result = directory / 'offline-update-result.json'
            cache = directory / 'updates.json'
            state = {'boot_id': checker.boot_id(), 'checked_at': '2026-11-17T10:00:00+00:00',
                     'updates': [{'kind': 'RPM', 'name': 'infinity-updater', 'source': 'infinityos', 'version': '2'},
                                 {'kind': 'Flatpak user', 'name': 'org.example.App', 'source': 'test', 'version': '1'}],
                     'release': {'version': '2.1'}, 'errors': [], 'rpm_check_ok': True}
            checker.save_state(state, cache)
            reconcile = checker.reconcile_offline_result
            with patch.object(checker, 'reconcile_offline_result',
                              side_effect=lambda value: reconcile(value, directory)), \
                 patch.object(checker, '_run') as command:
                for status in ('failed', 'success'):
                    result.write_text(json.dumps({'status': status}))
                    os.utime(result, (1794913200, 1794913200)) # 2026-11-17 11:00 UTC
                    actual = checker.read_state(cache)
                    if status == 'failed':
                        self.assertEqual(actual, state)
                    else:
                        self.assertEqual(actual['updates'], state['updates'][1:])
                        self.assertIsNone(actual['release'])
                        self.assertFalse(checker.fresh_state(actual))
                command.assert_not_called()
                # A later scan must retain newly discovered updates.
                state['checked_at'] = '2026-11-17T12:00:00+00:00'
                checker.save_state(state, cache)
                self.assertEqual(checker.read_state(cache), state)
                # Missing or corrupt results are not evidence of installation.
                result.write_text('{')
                self.assertEqual(checker.read_state(cache), state)
                result.unlink()
                self.assertEqual(checker.read_state(cache), state)
