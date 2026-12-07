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

    def test_security_coordinator_pauses_on_login_and_continues_on_next_lock(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {
                    'XDG_CACHE_HOME': f'{tmp}/cache',
                    'XDG_DATA_HOME': f'{tmp}/data',
                    'XDG_STATE_HOME': f'{tmp}/state',
                    'XDG_RUNTIME_DIR': f'{tmp}/run',
                }), \
                patch.object(MONITOR, 'acquire_login1_sleep_inhibitor', return_value=None):
            coord = MONITOR.SecurityCoordinator(grace_seconds=0.0, auto_init_db=False)
            self.addCleanup(coord.shutdown)

            events = []

            class DummyRunner:
                paused = False
                scanned_steps = 35
                total_steps = 100

                def pause(self):
                    self.paused = True
                    events.append('paused')
                    return True

                def resume(self):
                    self.paused = False
                    events.append('resumed')
                    return True

                def cancel(self):
                    events.append('cancelled')

            coord.runner = DummyRunner()
            coord.runner_mode = 'lockscreen'
            coord.screen_locked = True
            coord.state['lockscreen_scanning'] = True
            coord.state['percent'] = 35

            # Duplicate lock signal while already locked is idempotent
            coord.on_screen_locked()
            self.assertEqual(events, [])

            # User logs in / unlocks -> pauses immediately and preserves 35% progress
            state_after_unlock = coord.on_screen_unlocked()
            self.assertTrue(state_after_unlock['paused'])
            self.assertEqual(state_after_unlock['percent'], 35)
            self.assertEqual(state_after_unlock['status'], 'secured')
            self.assertEqual(events, ['paused'])

            # Next lock -> resumes existing scan right at 35%
            coord.on_screen_locked()
            for _ in range(20):
                if not coord.runner.paused:
                    break
                time.sleep(0.02)
            self.assertFalse(coord.runner.paused)
            self.assertEqual(coord.state['status'], 'scanning')
            self.assertEqual(coord.state['percent'], 35)
            self.assertEqual(events, ['paused', 'resumed'])


if __name__ == '__main__':
    unittest.main()
