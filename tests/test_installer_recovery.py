import hashlib
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
module = runpy.run_path(str(ROOT / "root/usr/libexec/infinityos-install-recovery.py"))
recovery = SimpleNamespace(**module)
context = recovery.recover.__globals__


class Transfer(list):
    def __init__(self, status, *lines):
        super().__init__(lines)
        self.rc = status


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "source"
        self.target = self.root / "target"
        self.source.mkdir()
        self.target.mkdir()
        self.args = ["-pogAXtlHrDx", "--stats", "--info=flist2,name,progress2",
                     "--exclude", "/dev/", str(self.source) + "/", str(self.target)]
        self.image = self.root / "image"
        self.image.write_bytes(b"live")
        self.digest = hashlib.sha256(b"live").hexdigest()

    def test_only_explicit_live_recovery_uses_the_new_copy_path(self):
        flag = f"rd.infinityos.recovery={self.digest}:{self.digest}"
        for line in (flag, "rd.live.image rd.live.check", "rd.live.image rd.debug"):
            with patch.object(Path, "read_text", return_value=line):
                read = Mock(return_value=Transfer(0))
                recovery.copy_live(Mock(), "rsync", self.args, read)
                read.assert_called_once_with("rsync", self.args)
        with patch.object(Path, "read_text", return_value=f"rd.live.image {flag}"):
            self.assertEqual(recovery.recovery_hashes(), [self.digest] * 2)
        with patch.object(Path, "read_text", return_value="rd.live.image rd.infinityos.recovery=oops"):
            with self.assertRaises(RuntimeError):
                recovery.recovery_hashes()

    def test_verify_ram_and_low_memory_media_before_mount(self):
        for cache in (True, False):
            mount = Mock()
            with patch.dict(context, RAM=self.root, fits_in_ram=lambda size: cache), \
                    patch.object(subprocess, "run") as run:
                recovery.mount_verified(self.image, self.target, self.digest, mount)
                self.assertEqual(run.called, cache)
                self.assertEqual(mount.called, not cache)
                if cache:
                    self.assertIn("ro,loop", run.call_args.args[0])
                mount.reset_mock()
                run.reset_mock()
                with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                    recovery.mount_verified(self.image, self.target, "0" * 64, mount)
                run.assert_not_called()
                mount.assert_not_called()

    def test_failed_ram_copy_falls_back_to_verified_media(self):
        mount = Mock()
        with patch.dict(context, RAM=self.root, fits_in_ram=lambda size: True), \
                patch.object(shutil, "copyfileobj", side_effect=OSError("no space")) as copy:
            recovery.mount_verified(self.image, self.target, self.digest, mount)
            copy.assert_called_once()
            mount.assert_called_once_with(self.image)
            mount.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                recovery.mount_verified(self.image, self.target, "0" * 64, mount)
            mount.assert_not_called()

    def test_single_retry_then_checksum_verification(self):
        failure = Transfer(23, "  199 199% (xfr#2, to-chk=0/1)",
                           "\rrsync: [sender] /usr/bin/test: Structure needs cleaning (117)")
        read = Mock(side_effect=[failure, Transfer(0)])
        with patch.dict(context, verify_copy=Mock()) as patched:
            progress = Mock()
            recovery.recover(self.args, self.digest, read, progress, Mock())
            progress.assert_called_once_with(failure[1].strip())
            self.assertIn("--checksum", read.call_args.args[1])
            self.assertNotIn("--exclude=/usr/share/icons/InfinityIcons/", read.call_args.args[1])
            patched["verify_copy"].assert_called_once_with(read.call_args.args[1])
            read = Mock(return_value=failure)
            with self.assertRaisesRegex(RuntimeError, "failed again"):
                recovery.recover(self.args, self.digest, read, Mock(), Mock())
            self.assertEqual(read.call_count, 2)

    def test_never_retry_destination_mixed_or_unknown_errors(self):
        for status, lines in [(23, []), (2, ["rsync: [sender] failed"]),
                              (23, ["rsync: [sender] failed", "rsync: [receiver] write failed"]),
                              (23, ["rsync: [generator] failed"]), (11, ["disk full"])]:
            with self.subTest(status=status, lines=lines):
                read = Mock(return_value=Transfer(status, *lines))
                with self.assertRaises(RuntimeError):
                    recovery.recover(self.args, self.digest, read, Mock(), Mock())
                self.assertEqual(read.call_count, 1)

    def test_icon_repair_needs_a_verified_backup_and_successful_copy(self):
        error = Transfer(23, 'rsync: [sender] read errors mapping "/live/usr/share/icons/InfinityIcons/x.svg"')
        for digest in ("0" * 64, self.digest):
            read = Mock(side_effect=[error, Transfer(0)])
            with patch.dict(context, ICON_IMAGE=self.image, RAM=self.root, verify_copy=Mock()) as patched, \
                    patch.object(subprocess, "run") as run:
                if digest != self.digest:
                    with self.assertRaisesRegex(RuntimeError, "InfinityIcons checksum"):
                        recovery.recover(self.args, digest, read, Mock(), Mock())
                    run.assert_not_called()
                else:
                    recovery.recover(self.args, digest, read, Mock(), Mock())
                    self.assertEqual([call.args[0][0] for call in run.call_args_list],
                                     ["mount", "rsync", "umount"])
                    self.assertEqual(patched["verify_copy"].call_count, 2)
                self.assertIn("--exclude=/usr/share/icons/InfinityIcons/", read.call_args.args[1])

    def test_icon_failure_never_exempts_unreadable_system_files(self):
        icon = 'rsync: [sender] "/live/usr/share/icons/InfinityIcons/x.svg"'
        system = 'rsync: [sender] "/live/usr/bin/test"'
        read = Mock(side_effect=[Transfer(23, icon, system), Transfer(23, system)])
        with patch.object(subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "failed again"):
                recovery.recover(self.args, self.digest, read, Mock(), Mock())
            run.assert_not_called()
        self.assertEqual(read.call_count, 2)

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("rsync"), "Fedora rsync")
    def test_real_copy_rejects_same_size_same_time_corruption(self):
        original = self.source / "kernel"
        original.write_bytes(b"system")
        subprocess.run(["rsync", *self.args], check=True, stdout=subprocess.DEVNULL)
        recovery.verify_copy(self.args)
        copied = self.target / "kernel"
        copied.write_bytes(b"broken")
        os.utime(copied, ns=(original.stat().st_atime_ns, original.stat().st_mtime_ns))
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            recovery.verify_copy(self.args)


if __name__ == "__main__":
    unittest.main()
