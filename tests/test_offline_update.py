"""Offline orchestration must never install without a complete backup."""
import hashlib
import importlib.util
import io
import json
from importlib.machinery import SourceFileLoader
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/libexec/infinityos-offline-update'
sys.path.insert(0, str(SOURCE.parents[1] / 'share/infinityos/updater'))
spec = importlib.util.spec_from_loader('offline_update', SourceFileLoader('offline_update', str(SOURCE)))
offline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(offline)


class OfflineTests(unittest.TestCase):
    def exercise(self, failure, previous=None, output=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            data = root / 'usr/lib/sysimage/libdnf5/offline'
            data.mkdir(parents=True)
            transaction = json.dumps({'rpms': [
                {'nevra': 'example-0:2-1.x86_64', 'action': 'Upgrade'},
                {'nevra': 'working-1-1.noarch', 'action': 'Install'},
            ]})
            (data / 'transaction.json').write_text(transaction)
            trigger = root / 'system-update'
            trigger.symlink_to(data)
            (root / 'run').mkdir()
            result_dir = root / 'var/lib/infinityos'
            result_dir.mkdir(parents=True)
            if previous:
                previous['transaction'] = hashlib.sha256(transaction.encode()).hexdigest()
                (result_dir / 'offline-update-result.json').write_text(json.dumps(previous))

            def path(value):
                return root / str(value).lstrip('/')
            commands = []
            def run(args, **kwargs):
                commands.append(args)
                if args[0] == '/usr/libexec/infinityos-backups-snapshot':
                    self.assertFalse(trigger.is_symlink())
                if '_execute' in args:
                    self.assertTrue(trigger.is_symlink())
                    self.assertEqual(json.loads((result_dir / 'offline-update-result.json').read_text())['status'],
                                     'running')
                if failure and failure in args:
                    if output:
                        kwargs['stdout'].write(output)
                    raise subprocess.CalledProcessError(1, args)
                return subprocess.CompletedProcess(args, 0, 'Create snapshot\n17\n')
            with patch.object(offline, 'Path', side_effect=path), patch.object(offline.subprocess, 'run', side_effect=run):
                code = offline.main()
            result_path = result_dir / 'offline-update-result.json'
            self.assertEqual(result_path.stat().st_mode & 0o777, 0o644)
            result = json.loads(result_path.read_text())
            return code, commands, result, trigger.is_symlink()

    def test_rtc_rollbacks_use_trusted_staging_time_without_rewinding(self):
        staged = 1_800_000_000_000_000_000
        saved = SimpleNamespace(st_mtime_ns=staged, st_uid=0, st_mode=stat.S_IFREG | 0o644)
        for seconds_behind in (3600, 7200, 0, -3600):
            with self.subTest(seconds_behind=seconds_behind), \
                    patch.object(offline.time, 'time_ns', return_value=staged - seconds_behind * 10**9), \
                    patch.object(offline.time, 'clock_settime_ns') as set_clock:
                offline.restore_staging_time(saved, io.StringIO())
                if seconds_behind > 0:
                    set_clock.assert_called_once_with(offline.time.CLOCK_REALTIME, staged)
                else:
                    set_clock.assert_not_called()

    def test_clock_rejects_untrusted_or_implausible_timestamps(self):
        for uid, mode, seconds in [(1000, 0o644, 3600), (0, 0o664, 3600), (0, 0o644, 86401)]:
            with self.subTest(uid=uid, mode=mode, seconds=seconds), \
                    patch.object(offline.time, 'time_ns', return_value=0), \
                    patch.object(offline.time, 'clock_settime_ns') as set_clock:
                saved = SimpleNamespace(st_mtime_ns=seconds * 10**9, st_uid=uid, st_mode=stat.S_IFREG | mode)
                with self.assertRaises(RuntimeError):
                    offline.restore_staging_time(saved, io.StringIO())
                set_clock.assert_not_called()

    def test_unrepairable_clock_leaves_packages_retryable_without_snapshot_or_install(self):
        with patch.object(offline, 'restore_staging_time', side_effect=PermissionError('setting clock denied')):
            code, commands, result, trigger = self.exercise(None)
        self.assertEqual(code, 1)
        self.assertFalse(trigger)
        self.assertEqual(commands, [])
        self.assertEqual(result['phase'], 'clock')
        self.assertEqual(result['held_packages'], [])

    def test_reboot_retries_only_after_shutdown_inhibitor(self):
        for error in ['Call to Reboot failed: Operation denied due to active block inhibitor',
                      'Operation inhibited by "akmods", reason is "Akmods Transaction running".']:
            denied = subprocess.CompletedProcess([], 1, stderr=error)
            ok = subprocess.CompletedProcess([], 0, stderr='')
            with self.subTest(error=error), patch.object(offline.subprocess, 'run',
                    side_effect=[denied, ok, denied, ok]) as run, patch.object(offline.time, 'sleep') as sleep:
                self.assertEqual(offline.reboot_when_ready(), 0)
                self.assertEqual(sleep.call_count, 2)
                self.assertEqual([call.args[0][0] for call in run.call_args_list],
                                 ['systemctl', 'plymouth', 'systemctl', 'systemctl'])
                for call in (run.call_args_list[0], run.call_args_list[-1]):
                    self.assertIn('--check-inhibitors=yes', call.args[0])

    def test_other_reboot_failures_are_reported_without_retry(self):
        failure = subprocess.CompletedProcess([], 1, stderr='Failed to connect to system bus')
        with patch.object(offline.subprocess, 'run', return_value=failure) as run:
            self.assertEqual(offline.reboot_when_ready(), 1)
            run.assert_called_once()

    def test_failed_backup_does_not_run_dnf(self):
        code, commands, result, trigger = self.exercise('/usr/libexec/infinityos-backups-snapshot')
        self.assertEqual(code, 1)
        self.assertEqual(len(commands), 1)
        self.assertFalse(trigger)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['phase'], 'backup')
        self.assertEqual({item['name'] for item in result['held_packages']}, {'example', 'working'})

    def test_failed_install_keeps_recovery_number_and_does_not_finalize_release(self):
        code, commands, result, trigger = self.exercise('_execute')
        self.assertEqual(code, 1)
        self.assertEqual(len(commands), 2)
        self.assertEqual(result['snapshot'], '17')
        self.assertEqual(result['phase'], 'transaction')
        self.assertEqual({item['name'] for item in result['held_packages']}, {'example', 'working'})
        self.assertFalse(trigger)

    def test_success_finalizes_only_after_dnf(self):
        held = {'name': 'previous', 'arch': 'x86_64', 'version': '3-1',
                'source': 'repo', 'nevra': 'previous-3-1.x86_64', 'phase': 'transaction'}
        code, commands, result, trigger = self.exercise(None, previous={'status': 'failed', 'held_packages': [held]})
        self.assertEqual(code, 0)
        self.assertEqual([a[0] for a in commands], ['/usr/libexec/infinityos-backups-snapshot',
                         '/usr/bin/dnf5', '/usr/libexec/infinityos-upgrade-release', 'systemctl'])
        self.assertEqual(result['status'], 'success')
        self.assertFalse(trigger)
        self.assertEqual(result['held_packages'], [held])

    def test_file_conflict_holds_only_the_implicated_build(self):
        code, _, result, trigger = self.exercise('_execute', output=(
            'file /example from install of example-2-1.x86_64 conflicts with file from package old-1-1.x86_64\n'))
        self.assertEqual(code, 1)
        self.assertFalse(trigger)
        self.assertEqual(result['phase'], 'file_conflict')
        self.assertEqual([item['name'] for item in result['held_packages']], ['example'])

    def test_previous_interrupted_attempt_does_not_execute_dnf_or_take_another_snapshot(self):
        previous = {'status': 'running', 'phase': 'backup', 'attempted_packages': [
            {'name': 'example', 'version': '2-1', 'arch': 'x86_64', 'source': 'repo',
             'nevra': 'example-2-1.x86_64'}]}
        code, commands, result, trigger = self.exercise(None, previous=previous)
        self.assertEqual(code, 1)
        self.assertEqual(commands, [])
        self.assertFalse(trigger)
        self.assertTrue(result['interrupted'])
        self.assertEqual(result['held_packages'][0]['name'], 'example')

    def test_changed_rpm_database_allows_a_fresh_transaction(self):
        code, _, result, trigger = self.exercise('_execute', output=(
            'The system has been modified since the offline transaction was prepared. To reschedule, run: dnf upgrade'))
        self.assertEqual(code, 1)
        self.assertFalse(trigger)
        self.assertEqual(result['phase'], 'rpmdb_changed')
        self.assertEqual(result['held_packages'], [])
