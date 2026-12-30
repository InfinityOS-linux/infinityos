"""Unit tests for ClamAV/YARA version inspection, incremental scan cache, pause/resume, and quarantine."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
CONFIG_SHARE = REPO / 'packages/infinity-config/root/usr/share/infinityos'
if str(CONFIG_SHARE) not in sys.path:
    sys.path.insert(0, str(CONFIG_SHARE))

import config_security as sec  # noqa: E402


def _load_script(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


HELPER = _load_script(
    'infinityos_security_helper',
    REPO / 'packages/infinity-config/root/usr/libexec/infinityos-security-helper',
)
MONITOR = _load_script(
    'infinityos_security_monitor',
    REPO / 'packages/infinity-config/root/usr/libexec/infinityos-security-monitor',
)


class SecurityBackendTests(unittest.TestCase):
    def test_login_review_opens_security_only_for_active_findings(self):
        review = _load_script('infinityos_review_threats',
                              REPO / 'packages/infinity-config/root/usr/libexec/infinityos-review-threats')
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, XDG_DATA_HOME=directory), \
                patch.object(review.os, 'execl') as launch:
            review.main()
            sec.save_threats([{'state': 'quarantined'}, {
                'state': 'active', 'engine': sec.LEGACY_YARA_SELF_MATCH[0],
                'signature': sec.LEGACY_YARA_SELF_MATCH[1], 'sha256': sec.LEGACY_YARA_SELF_MATCH[2],
            }])
            review.main()
            launch.assert_not_called()
            active = {'id': 'finding-a', 'state': 'active'}
            sec.save_threats([active])
            review.main()
            launch.assert_called_once_with('/usr/bin/infinity-config', 'infinity-config', '--review-threats')
            self.assertTrue(sec.has_unseen_threats(), 'spawning the application is not a review')
            sec.acknowledge_displayed_threats(sec.load_threats())
            active['detected_at'] = 'later scan'
            sec.save_threats([active, {'id': 'quarantine', 'state': 'quarantined'}])
            launch.reset_mock()
            review.main()
            launch.assert_not_called()
            self.assertEqual(sec.load_threats()[0]['state'], 'active')
            sec.save_threats([active, {'id': 'finding-b', 'state': 'active'}])
            review.main()
            launch.assert_called_once()
            sec.acknowledge_displayed_threats(sec.load_threats())
            self.assertFalse(sec.has_unseen_threats())

    def test_kiwi_workstation_ships_clamav_and_yara_out_of_the_box(self):
        tree = ET.parse(REPO / 'teams/workstation.xml').getroot()
        pkgs = {
            el.get('name')
            for group in tree.findall('./packages')
            if 'Infinity-GNOME-Live' in (group.get('profiles') or '')
            for el in group.findall('package')
        }
        for required in ('clamav', 'clamav-freshclam', 'clamav-data', 'yara'):
            self.assertIn(required, pkgs)

    def test_cvd_header_and_database_info_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_dir = Path(tmp) / 'clamav'
            db_dir.mkdir()
            daily_hdr = b'ClamAV-VDB:30 Nov 2026 08-15 +0000:27482:2071420:90:deadbeef:sig:builder:1764490500'
            main_hdr = b'ClamAV-VDB:10 Sep 2026 12-00 +0000:62:6647427:90:beadfeed:sig:builder:1757505600'
            (db_dir / 'daily.cld').write_bytes(daily_hdr.ljust(512, b'\x00'))
            (db_dir / 'main.cvd').write_bytes(main_hdr.ljust(512, b'\x00'))

            with patch.object(sec.shutil, 'which', return_value='/usr/bin/clamscan'), \
                    patch.object(sec, '_command_line', return_value='ClamAV 1.4.2/27482/Mon Nov 30 08:15:00 2026'):
                info = sec.clamav_database_info(db_dir=db_dir, status_file=Path(tmp) / 'missing.json')

            self.assertTrue(info['installed'])
            self.assertTrue(info['ready'])
            self.assertEqual(info['engine_version'], '1.4.2')
            self.assertEqual(info['version'], '27482')
            self.assertEqual(info['main_version'], '62')
            self.assertEqual(info['display_version'], 'Daily v27482 • Main v62')
            self.assertEqual(info['signatures'], 2071420 + 6647427)

    def test_bundled_yara_rules_metadata_and_rule_count(self):
        bundled = CONFIG_SHARE / 'security/yara-rules'
        rule_files = sec.active_yara_rule_files(var_dir=Path('/nonexistent'), bundled_dir=bundled)
        self.assertGreaterEqual(len(rule_files), 2)
        count = sec.count_yara_rules(rule_files)
        self.assertEqual(count, 12)

        with patch.object(sec.shutil, 'which', return_value='/usr/bin/yara'), \
                patch.object(sec, '_command_line', return_value='4.5.2'):
            info = sec.yara_database_info(var_dir=Path('/nonexistent'), bundled_dir=bundled)
        self.assertTrue(info['ready'])
        self.assertEqual(info['version'], '2026.12.05')
        self.assertEqual(info['rule_count'], 12)
        self.assertEqual(info['engine_version'], '4.5.2')

    @unittest.skipUnless(shutil.which('yara') and shutil.which('yarac'), 'requires YARA tools')
    def test_curated_yara_rules_do_not_flag_their_own_sources(self):
        bundled = CONFIG_SHARE / 'security/yara-rules'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            var_dir = path / 'yara'
            HELPER.compile_and_update_yara(var_dir=var_dir, bundled_dir=bundled, fetch_remote=False)
            cmd = ['yara', '-C', str(var_dir / 'rules.yarac')]
            for rules in sec.active_yara_rule_files(var_dir=var_dir, bundled_dir=bundled):
                result = subprocess.run([*cmd, str(rules)], capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout, '', rules.name)

            fixture = path / 'indicators.yar'
            fixture.write_bytes(b'kd' b'evtmpfsi\x00/tmp/kin' b'sing\x00cron' b'tab -l')
            result = subprocess.run([*cmd, str(fixture)], capture_output=True, text=True, check=True)
            self.assertIn(f'Linux_Malware_Kinsing_Dropper {fixture}', result.stdout)

    def test_legacy_yara_self_matches_clear_without_hiding_other_findings(self):
        engine, signature, digest = sec.LEGACY_YARA_SELF_MATCH
        active = {'id': 'self-match', 'engine': engine, 'signature': signature, 'sha256': digest, 'state': 'active'}
        other_findings = [
            dict(active, id='other-content', sha256='a' * 64),
            dict(active, id='other-signature', signature='YARA.Other'),
            dict(active, id='quarantined', state='quarantined'),
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'XDG_DATA_HOME': tmp}):
            sec.save_threats([active, *other_findings])
            self.assertEqual(sec.load_threats(), other_findings)
            self.assertEqual(sec.default_state()['threats_count'], 2)
            with patch.object(sec, 'sha256_file', return_value=digest):
                self.assertIsNone(sec.record_threat(Path(tmp) / 'legacy.yar', signature, engine))

    def test_incremental_scan_index_skips_unchanged_and_rescans_on_db_bump(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = root / 'Downloads/archive.bin'
            sample.parent.mkdir(parents=True)
            sample.write_bytes(b'clean payload')
            st = sample.stat()

            idx = sec.ScanIndex(root / 'index.sqlite')
            self.addCleanup(idx.close)
            self.assertFalse(idx.is_verified(sample, st, '27482', '2026.11.30', True, True))

            idx.mark_verified([(str(sample), st.st_size, st.st_mtime_ns)], '27482', '2026.11.30')
            self.assertTrue(idx.is_verified(sample, st, '27482', '2026.11.30', True, True))
            # Newer ClamAV or YARA DB forces re-verification
            self.assertFalse(idx.is_verified(sample, st, '27483', '2026.11.30', True, True))
            self.assertFalse(idx.is_verified(sample, st, '27482', '2026.12.01', True, True))

    def test_quarantine_restore_allowlist_and_delete(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {'XDG_CACHE_HOME': f'{tmp}/cache', 'XDG_DATA_HOME': f'{tmp}/data'}):
            suspect = Path(tmp) / 'Downloads/dropper.sh'
            suspect.parent.mkdir(parents=True)
            suspect.write_text('#!/bin/sh\necho test-payload\n', encoding='utf-8')
            os.chmod(suspect, 0o755)

            entry = sec.record_threat(suspect, 'Linux.Test.Dropper', 'ClamAV')
            self.assertIsNotNone(entry)
            tid = entry['id']

            quarantined = sec.quarantine_threat(tid)
            self.assertFalse(suspect.exists())
            qpath = Path(quarantined['quarantine_path'])
            self.assertTrue(qpath.is_file())
            self.assertEqual(stat.S_IMODE(qpath.stat().st_mode), 0o400)

            sec.restore_threat(tid, allow=True)
            self.assertTrue(suspect.is_file())
            self.assertEqual(stat.S_IMODE(suspect.stat().st_mode), 0o755)
            # Allowlisted SHA-256 must not be re-flagged
            self.assertIsNone(sec.record_threat(suspect, 'Linux.Test.Dropper', 'ClamAV'))

            # Non-allowlisted delete removes the file
            other = Path(tmp) / 'Downloads/bad2.bin'
            other.write_bytes(b'bad-two')
            entry2 = sec.record_threat(other, 'YARA.Test_Rule', 'YARA')
            sec.delete_threat(entry2['id'])
            self.assertFalse(other.exists())
            self.assertEqual(sec.load_threats(), [])

    def test_scan_runner_detects_threats_and_supports_sigstop_pause_resume(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {
                    'XDG_CACHE_HOME': f'{tmp}/cache',
                    'XDG_DATA_HOME': f'{tmp}/data',
                    'PATH': f"{tmp}/bin:{os.environ.get('PATH', '')}",
                }):
            bin_dir = Path(tmp) / 'bin'
            bin_dir.mkdir()
            # Fake clamscan that sleeps briefly so SIGSTOP/SIGCONT can be exercised mid-stream
            fake_clam = bin_dir / 'clamscan'
            fake_clam.write_text(
                '#!/usr/bin/python3\n'
                'import sys, time\n'
                'lst = sys.argv[sys.argv.index("-f") + 1]\n'
                'for line in open(lst, encoding="utf-8"):\n'
                '    p = line.strip()\n'
                '    time.sleep(0.15)\n'
                '    if "infected" in p:\n'
                '        print(f"{p}: Eicar-Test-Signature FOUND", flush=True)\n'
                '    else:\n'
                '        print(f"{p}: OK", flush=True)\n',
                encoding='utf-8',
            )
            fake_clam.chmod(0o755)

            fake_yara = bin_dir / 'yara'
            fake_yara.write_text(
                '#!/usr/bin/python3\n'
                'import sys\n'
                'lst = sys.argv[-1]\n'
                'for line in open(lst, encoding="utf-8"):\n'
                '    p = line.strip()\n'
                '    if p.endswith("rootkit.elf"):\n'
                '        print(f"Linux_Rootkit_Diamorphine {p}", flush=True)\n',
                encoding='utf-8',
            )
            fake_yara.chmod(0o755)

            work = Path(tmp) / 'work'
            work.mkdir()
            clean_file = work / 'notes.txt'
            infected_file = work / 'infected.bin'
            rootkit_file = work / 'rootkit.elf'
            for f in (clean_file, infected_file, rootkit_file):
                f.write_bytes(b'content')

            idx = sec.ScanIndex(Path(tmp) / 'cache/idx.sqlite')
            self.addCleanup(idx.close)
            targets = sec.collect_scan_targets(scope='custom', custom_target=work)
            runner = sec.ScanRunner(
                targets=targets,
                engines='both',
                lockscreen=True,
                index=idx,
                clamav_info={'ready': True, 'version': '27482'},
                yara_info={'ready': True, 'version': '2026.11.30', 'rule_files': ['/fake/rules.yar']},
            )

            result_holder = {}
            worker = threading.Thread(target=lambda: result_holder.setdefault('res', runner.run()))
            worker.start()

            # Wait until fake clamscan subprocess is spawned, then pause & verify stopped state
            for _ in range(40):
                if runner._proc is not None:
                    break
                time.sleep(0.02)
            self.assertIsNotNone(runner._proc)
            self.assertTrue(runner.pause())
            self.assertTrue(runner.paused)
            time.sleep(0.05)
            self.assertTrue(runner.resume())
            self.assertFalse(runner.paused)
            worker.join(timeout=10)

            res = result_holder['res']
            self.assertFalse(res['cancelled'])
            self.assertEqual(len(res['threats']), 2)
            # Clean file is verified in index, while infected files are NOT marked clean
            self.assertTrue(idx.is_verified(clean_file.resolve(), clean_file.stat(), '27482', '2026.11.30', True, True))
            self.assertFalse(idx.is_verified(infected_file.resolve(), infected_file.stat(), '27482', '2026.11.30', True, True))
            self.assertFalse(idx.is_verified(rootkit_file.resolve(), rootkit_file.stat(), '27482', '2026.11.30', True, True))

    def test_helper_strips_freshclam_example_and_compiles_valid_yara_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / 'freshclam.conf'
            conf.write_text('# Comment\nExample\nDatabaseMirror database.clamav.net\n', encoding='utf-8')
            HELPER.prepare_freshclam_conf(conf)
            self.assertIn('# Example', conf.read_text(encoding='utf-8'))

            bundled = Path(tmp) / 'bundled'
            bundled.mkdir()
            (bundled / 'good.yar').write_text('rule Good_Test { condition: true }\n', encoding='utf-8')
            (bundled / 'version.json').write_text('{"version": "2026.11.30", "source": "unit-test"}\n', encoding='utf-8')
            var_dir = Path(tmp) / 'var-yara'
            sec.atomic_write_json(var_dir / 'version.json', {'version': '2026.11.29', 'source': 'unit-test'})
            with patch.object(HELPER.shutil, 'which', return_value=None):
                meta = HELPER.compile_and_update_yara(var_dir=var_dir, bundled_dir=bundled, fetch_remote=False)
            self.assertEqual(meta['version'], '2026.11.30')
            self.assertEqual(meta['rule_count'], 1)
            self.assertTrue((var_dir / 'version.json').is_file())

    def test_ensure_clamav_initialized_updates_when_db_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_dir = Path(tmp) / 'clamav'
            db_dir.mkdir()
            status_file = Path(tmp) / 'status.json'
            calls = []

            def fake_update(engine, interactive=True):
                calls.append((engine, interactive))
                hdr = b'ClamAV-VDB:30 Nov 2026 08-15 +0000:27482:2071420:90:deadbeef:sig:builder:1764490500'
                (db_dir / 'daily.cld').write_bytes(hdr.ljust(512, b'\x00'))
                return True, '{}'

            with patch.object(sec.shutil, 'which', return_value='/usr/bin/clamscan'), \
                    patch.object(sec, '_command_line', return_value='ClamAV 1.4.2'), \
                    patch.object(sec, 'update_database_privileged', side_effect=fake_update):
                info = sec.ensure_clamav_initialized(db_dir=db_dir, status_file=status_file, interactive=False)
                self.assertTrue(info['ready'])
                self.assertEqual(info['version'], '27482')
                self.assertEqual(calls, [('clamav', False)])

                # Already initialized -> does not invoke update again
                sec.ensure_clamav_initialized(db_dir=db_dir, status_file=status_file, interactive=False)
                self.assertEqual(len(calls), 1)


class Timer:
    """The test advances the wall clock and fires timers independently."""
    def __init__(self, seconds, callback):
        self.seconds, self.fire = seconds, callback
        self.cancelled = False

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


class AutomaticScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.home = base / 'home'
        self.home.mkdir()
        self.calls = base / 'calls'
        self.enabled = True
        self.excluded = []
        self.now = 1800000000
        self.clam = dict(installed=True, ready=True, version='c1')
        self.yara = dict(installed=True, ready=True, version='y1', rule_files=['example.yar'])
        self.enterContext(patch.dict(os.environ, HOME=str(self.home),
                                     XDG_CACHE_HOME=str(base/'cache'), XDG_DATA_HOME=str(base/'data'),
                                     PATH=str(base) + ':' + os.environ['PATH']))
        self.enterContext(patch.object(sec, 'scan_hotspots', return_value=[]))
        self.info = self.enterContext(patch.object(sec, 'clamav_database_info', return_value=self.clam))
        self.enterContext(patch.object(sec, 'yara_database_info', return_value=self.yara))
        self.enterContext(patch.object(MONITOR, 'is_live_user', return_value=False))
        self.enterContext(patch.object(MONITOR, 'read_user_preferences',
                                       side_effect=lambda: (self.enabled, False, self.excluded)))
        self.inhibit = self.enterContext(patch.object(MONITOR, 'acquire_login1_sleep_inhibitor',
                                                      side_effect=lambda: os.open(os.devnull, os.O_RDONLY)))
        for engine in ('clamscan', 'yara'):
            executable = base / engine
            executable.write_text("""#!/usr/bin/python3
import pathlib, sys, time
base = pathlib.Path(__file__).parent
engine = pathlib.Path(__file__).name
for number, line in enumerate(open(sys.argv[-1])):
    path = pathlib.Path(line.rstrip('\\n'))
    with (base/'calls').open('a') as log:
        print(engine, path.name, file=log)
    if number == 7 and (base/'stop-after-seven').exists():
        time.sleep(20)
    if (base/('block-' + engine)).exists():
        time.sleep(20)
    if (base/('fail-' + engine)).exists():
        sys.exit(2)
    if engine == 'clamscan':
        print(f'{path}: OK', flush=True)
if (base / ('late-fail-' + engine)).exists():
    sys.exit(2)
""")
            executable.chmod(0o755)
        self.restart()

    def restart(self):
        if hasattr(self, 'coord'):
            self.coord.shutdown()
        self.coord = MONITOR.SecurityCoordinator(auto_init_db=False, timer=Timer, clock=lambda: self.now)
        self.addCleanup(self.coord.shutdown)

    def lock_on_ac(self):
        self.coord.set_power(False)
        self.coord.on_screen_locked()

    def finish_worker(self):
        job = self.coord.job
        if job:
            job.thread.join(timeout=5)
        with self.coord._lock:
            self.assertIsNone(self.coord.job)

    def wait_for(self, condition):
        for _ in range(300):
            if condition():
                return
            time.sleep(.01)
        self.fail(f'Timed out with {self.coord.state}')

    def test_power_and_delay_gate_preparation_and_cooldown(self):
        c = self.coord
        c.on_screen_locked()
        self.assertEqual(c.state['automatic_state'], 'power')
        self.assertIsNone(c._timer)
        c.set_power(True)
        self.info.assert_not_called()
        c.set_power(False)
        timer = c._timer
        self.assertEqual(timer.seconds, 60)
        c.on_screen_locked()
        c.set_power(False)
        self.assertIs(c._timer, timer)
        c.set_power(None)
        self.assertTrue(timer.cancelled)
        timer.fire()  # a callback already dispatched cannot start a scan
        self.info.assert_not_called()
        c.set_power(False)
        c.set_sleeping(True)
        self.assertIsNone(c._timer)
        c.set_sleeping(False)
        self.inhibit.assert_not_called()
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(c.state['last_automatic'], self.now)
        self.assertEqual(c.state['next_eligible'], self.now + 86400)
        self.assertIsNone(c._sleep_inhibit_fd)
        c.on_screen_unlocked()
        self.now += 86399
        self.restart()
        self.lock_on_ac()
        self.assertEqual(self.coord.state['automatic_state'], 'cooldown')
        self.assertEqual(self.coord._timer.seconds, 1)
        self.info.assert_called_once()
        self.now += 1
        self.coord._timer.fire()
        self.assertEqual(self.coord._timer.seconds, 60)
        self.coord._timer.fire()
        self.finish_worker()
        self.assertEqual(self.info.call_count, 2)

    def test_partial_batch_resumes_at_35_percent(self):
        for i in range(10):
            (self.home / f'file-{i}').write_text('test')
        block = self.home.parent / 'stop-after-seven'
        block.touch()
        self.lock_on_ac()
        c = self.coord
        # Wait until the monitor has consumed all seven verdicts, independent
        # of the scanner subprocess's output buffering or thread scheduling.
        ready = threading.Event()
        scan_list = sec.ScanRunner._scan_list

        def observe(runner, cmd, entries, consume, **kwargs):
            def observe_line(line):
                consume(line)
                if len(entries) == 3:
                    ready.set()
            return scan_list(runner, cmd, entries, observe_line, **kwargs)

        with patch.object(sec.ScanRunner, '_scan_list', observe):
            c._timer.fire()
            self.assertTrue(ready.wait(5))
        first = self.calls.read_text().splitlines()[:7]
        c.on_screen_unlocked()
        self.finish_worker()
        self.assertEqual(c.state['percent'], 35)
        block.unlink()
        self.lock_on_ac()
        self.assertEqual(c._timer.seconds, 10)
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(c.state['percent'], 100)
        calls = self.calls.read_text().splitlines()
        for checked in first:
            self.assertEqual(calls.count(checked), 1)
        self.assertEqual(sum(call.startswith('yara ') for call in calls), 10)

    def test_daily_pass_only_checks_changed_files_or_signatures(self):
        for name in ('one', 'two'):
            (self.home / name).write_text('sample')
        self.lock_on_ac()
        c = self.coord
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(len(self.calls.read_text().splitlines()), 4)
        self.calls.unlink()
        for step in range(2):
            self.now += 86400
            if step:
                self.yara['version'] = 'y2'
                (self.home / 'one').write_text('new content')
            c._timer.fire()
            c._timer.fire()
            self.finish_worker()
            self.assertEqual(c.state['last_automatic'], self.now)
            if not step:
                self.assertFalse(self.calls.exists())
        self.assertCountEqual(self.calls.read_text().splitlines(), ['clamscan one', 'yara one', 'yara two'])

    def test_unusual_filenames_cannot_split_a_manifest(self):
        for name in ('ordinary', 'two\nlines', os.fsdecode(b'non-utf8-\xff')):
            (self.home / name).write_text('sample')
        self.lock_on_ac()
        self.coord._timer.fire()
        self.finish_worker()
        self.assertEqual(self.coord.state['last_automatic'], self.now)
        self.assertEqual(len(self.calls.read_text().splitlines()), 6)
        self.assertEqual(self.coord.index.prepare(self.coord.index.versions, [], lambda: False), ([], []))

    def test_unlock_resume_across_restart_and_battery(self):
        file = self.home/'document'
        file.write_text('this is a test')
        block = self.home.parent/'block-yara'
        block.touch()
        self.lock_on_ac()
        c = self.coord
        c._timer.fire()
        self.wait_for(lambda: self.calls.exists() and 'yara' in self.calls.read_text())
        c.on_screen_unlocked()
        self.finish_worker()
        self.assertTrue(c.state['paused'])
        self.assertEqual(c.state['percent'], 50)
        self.assertIsNone(c._sleep_inhibit_fd)
        self.now += 3*3600
        self.restart()
        c = self.coord
        c.set_power(True)
        c.on_screen_locked()
        c.handle_command({'command': 'resume'})
        self.assertIsNone(c.job)
        self.assertEqual(c.state['percent'], 50)
        c.set_power(False)
        self.assertEqual(c._timer.seconds, 10)
        block.unlink()
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(c.state['percent'], 100)
        self.assertEqual(self.calls.read_text().splitlines(), ['clamscan document', 'yara document', 'yara document'])
        self.assertFalse(c.state['automatic_pending'])

    def test_unplug_while_discovering_and_disabling_on_resume(self):
        (self.home/'sample').write_text('data')
        c = self.coord
        started = threading.Event()
        resume = threading.Event()
        original = c.index._eligible

        def block(*args):
            started.set()
            resume.wait(3)
            return original(*args)

        with patch.object(c.index, '_eligible', side_effect=block):
            self.lock_on_ac()
            c._timer.fire()
            self.assertTrue(started.wait(2))
            c.set_power(True)
            self.assertTrue(c.state['paused'])
            self.assertIsNone(c._sleep_inhibit_fd)
            resume.set()
            self.finish_worker()
        self.assertFalse(self.calls.exists())
        c.set_power(False)
        self.enabled = False
        c.maintenance_tick()
        self.assertIsNone(c._timer)
        self.enabled = True
        c.maintenance_tick()
        self.assertEqual(c._timer.seconds, 10)
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(c.state['automatic_state'], 'cooldown')

    def test_unplug_during_clamav_and_explicit_cancel(self):
        (self.home/'sample').write_text('data')
        block = self.home.parent/'block-clamscan'
        block.touch()
        self.lock_on_ac()
        c = self.coord
        c._timer.fire()
        self.wait_for(self.calls.exists)
        c.set_power(True)
        self.finish_worker()
        self.assertEqual(c.state['automatic_state'], 'power')
        self.assertTrue(c.state['paused'])
        c.cancel_scan()
        c.set_power(False)
        self.assertFalse(c.state['automatic_pending'])
        self.assertIsNone(c._timer)
        c.on_screen_unlocked()
        c.on_screen_locked()
        self.assertEqual(c._timer.seconds, 60)

    def test_late_clamav_failure_retries_even_after_all_verdicts(self):
        for i in range(64):
            (self.home / str(i)).write_text('data')
        fail = self.home.parent / 'late-fail-clamscan'
        fail.touch()
        self.lock_on_ac()
        c = self.coord
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(c.state['automatic_state'], 'retry')
        self.assertIsNone(c.state['last_automatic'])
        fail.unlink()
        self.now += 900
        c._timer.fire()
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(self.calls.read_text().count('clamscan '), 128)
        self.assertEqual(self.calls.read_text().count('yara '), 64)
        self.assertEqual(c.state['last_automatic'], self.now)

    def test_pending_and_failed_states_survive_threat_count_refresh(self):
        self.assertEqual(sec.default_state()['status'], 'pending')
        sec.sync_threats_count_in_state(0)
        self.assertEqual(sec.read_json(sec.state_file_path(), {})['status'], 'pending')
        self.yara['ready'] = False
        self.coord.start_manual_scan()
        self.finish_worker()
        sec.sync_threats_count_in_state(0)
        self.assertEqual(sec.read_json(sec.state_file_path(), {})['status'], 'incomplete')

    def test_failed_checks_retry_without_false_clean_state(self):
        (self.home/'sample').write_text('data')
        self.lock_on_ac()
        c = self.coord
        self.yara['ready'] = False
        fail = self.home.parent/'fail-yara'
        fail.touch()
        for delay in (900, 3600, 21600, 21600):
            c._timer.fire()
            self.finish_worker()
            self.assertEqual(c.state['automatic_state'], 'retry')
            self.assertIsNone(c.state['last_scan_completed'])
            self.assertIsNone(c.state['last_automatic'])
            self.assertEqual(c._timer.seconds, delay)
            self.yara['ready'] = True
            self.now += delay
            c._timer.fire()
        fail.unlink()
        c._timer.fire()
        self.finish_worker()
        self.assertEqual(c.state['automatic_state'], 'cooldown')
        self.assertEqual(self.calls.read_text().count('clamscan sample'), 1)

    def test_resumed_queue_revalidates_files_engines_and_exclusions(self):
        index = self.coord.index
        for name in ('file-a', 'file-b', 'file-c'):
            (self.home/name).write_text('sample')
        index.begin()
        clam, yara = index.prepare(('a', 'b'), [], lambda: False)
        self.assertEqual(len(yara), 3)
        index.checked('clamav', [((str(p), sz, mt), False) for p, sz, mt in clam])
        (self.home/'file-a').write_text('sample changed')
        clam, yara = index.prepare(('a', 'b2'), [str(self.home/'file-c')], lambda: False)
        self.assertEqual([entry[0].name for entry in clam], ['file-a'])
        self.assertEqual({entry[0].name for entry in yara}, {'file-a', 'file-b'})

    def test_manual_scans_preempt_but_only_full_coverage_replaces_the_daily_pass(self):
        (self.home/'sample').write_text('data')
        block = self.home.parent/'block-yara'
        block.touch()
        self.lock_on_ac()
        c = self.coord
        c._timer.fire()
        self.wait_for(lambda: self.calls.exists() and 'yara' in self.calls.read_text())
        c.on_screen_unlocked()
        c.set_power(True)
        self.assertTrue(c.start_manual_scan('custom', 'clamav', str(self.home/'sample'))['ok'])
        self.wait_for(lambda: c.job is None)
        self.assertTrue(c.state['automatic_pending'])
        self.assertIsNone(c.state['last_automatic'])
        self.assertEqual(c.state['percent'], 50)
        block.unlink()
        self.assertTrue(c.start_manual_scan()['ok'])
        self.finish_worker()
        self.assertFalse(c.state['automatic_pending'])
        self.assertIsNone(c.state['last_automatic'])
        self.assertEqual(c.state['next_eligible'], self.now + 86400)


if __name__ == '__main__':
    unittest.main()
