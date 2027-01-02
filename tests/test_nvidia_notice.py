import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

UPDATER = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater'
sys.path.insert(0, str(UPDATER.parents[5] / 'infinity-setup/root/usr/share/infinityos'))
sys.path.insert(0, str(UPDATER))
import nvidia_notice as notice


class NvidiaNoticeTests(unittest.TestCase):
    def test_driver_versions(self):
        with tempfile.TemporaryDirectory() as directory:
            module = Path(directory) / 'version'
            library = Path(directory) / 'libGLX_nvidia.so.0'
            self.assertIsNone(notice.driver_versions(module, library))
            module.write_text('620.73.04\n')
            target = library.with_name('libGLX_nvidia.so.620.85.02')
            target.touch()
            library.symlink_to(target)
            self.assertEqual(notice.driver_versions(module, library), ('620.73.04', '620.85.02'))
            module.write_text('620.85.02\n')
            self.assertIsNone(notice.driver_versions(module, library))

    def test_build_restart_and_persistent_mismatch(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(notice, 'driver_versions', return_value=('1.0', '2.0')) as versions, \
                patch.object(notice.subprocess, 'run') as run:
            state = Path(directory) / 'notice.json'
            run.return_value = subprocess.CompletedProcess([], 1, '')
            notice.check(state)
            self.assertEqual(json.loads(state.read_text())['status'], 'waiting')
            run.return_value = subprocess.CompletedProcess([], 0, '2.0\n')
            notice.check(state)
            self.assertEqual(json.loads(state.read_text())['status'], 'restart')
            run.reset_mock()
            notice.check(state)
            self.assertEqual([call.args[0][0] for call in run.call_args_list], ['modinfo'])
            old = json.loads(state.read_text())
            old['boot'] = 'previous boot'
            state.write_text(json.dumps(old))
            notice.check(state)
            self.assertEqual(json.loads(state.read_text())['status'], 'repair')
            versions.return_value = None
            notice.check(state)
            self.assertFalse(state.exists())

    def test_delivery_failure_is_retried(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(notice, 'driver_versions', return_value=('1.0', '2.0')), \
                patch.object(notice.subprocess, 'run', side_effect=[
                    subprocess.CompletedProcess([], 0, '2.0'),
                    subprocess.CalledProcessError(1, 'notify-send')]):
            state = Path(directory) / 'notice.json'
            with self.assertRaises(subprocess.CalledProcessError):
                notice.check(state)
            self.assertFalse(state.exists())
