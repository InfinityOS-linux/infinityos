import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODULE = runpy.run_path(str(ROOT / "services/installer-reports/installer-report.py"))
collect = MODULE["collect"]
classify = MODULE["classify"]


class InstallerReportTests(unittest.TestCase):
    def test_only_allowlisted_evidence_leaves_collector(self):
        secret = "PRIVATE@example.com /home/alice token=SECRET 192.0.2.1 sda SERIAL=12345678"
        message = ("Failed to install the live image: rsync could not read some files "
                   "from the installation media (exit code 23). " + secret)
        exception = {"backendException": {"name": secret, "message": message,
                                          "contextData": {"context": secret}}}
        with patch.dict(collect.__globals__, {
                "command": lambda *args: secret,
                "live_environment": lambda: ("erofs", "requested"),
                "log_tail": lambda path: "rsync: [sender] Input/output error " + secret,
                "metadata": lambda *args: "unknown",
        }), patch("os.uname", return_value=os.uname_result(
                ("Linux", secret, "7.3.11-" + secret, secret, secret))):
            report = collect(exception)
        self.assertIn(report.pop("firmware"), ("uefi", "bios"))
        self.assertEqual(report, {
            "infinityos": "unknown", "build": "unknown", "arch": "unknown",
            "kernel": "7.3.11", "anaconda": "unknown", "webui": "90",
            "liveFilesystem": "erofs", "mediaCheck": "requested",
            "failure": "rsync-23", "signals": ["rsync-sender", "io-error"],
        })

    def test_live_source_read_errors_survive_teardown_without_identifiers(self):
        logs = (
            "rsync: [sender] read errors mapping /run/install/sources/mount-0000-live_os_image/"
            "usr/lib/python3.15/site-packages/sos/PRIVATE: Structure needs cleaning (117)\n"
            "rsync: [sender] /usr/share/icons/InfinityIcons/PRIVATE: Operation not supported (95)\n"
            "rsync error: some files were not transferred (code 23)\nTearDownSourcesTask"
        )
        self.assertEqual(classify({}, logs), ("rsync-23", [
            "rsync-sender", "structure-needs-cleaning", "operation-unsupported",
            "live-source-error", "sos-read", "infinity-icons-read", "system-files-read",
        ]))
        with patch.object(Path, "read_text", side_effect=[
                "58 42 7:0 / /run/rootfsbase ro - erofs /dev/loop0 ro\n",
                "rd.live.image rd.live.check root=PRIVATE token=SECRET"]), \
                patch.dict(collect.__globals__, command=lambda *args: ""):
            self.assertEqual(MODULE["live_environment"](), ("erofs", "requested"))

    def test_media_result_requires_explicit_evidence(self):
        for result, expected in (("PASS", "passed"), ("FAIL", "failed")):
            with patch.object(Path, "read_text", side_effect=["", "rd.live.check"]), \
                    patch.dict(collect.__globals__, command=lambda *args:
                               f"The media check is complete, the result is: {result}."):
                self.assertEqual(MODULE["live_environment"]()[1], expected)
        for result in ("payload-verified", "payload-failed", "PRIVATE"):
            with patch.object(Path, "read_text", side_effect=["", "rd.infinityos.recovery=abc", result]):
                self.assertEqual(MODULE["live_environment"]()[1],
                                 "recovery-requested" if result == "PRIVATE" else result)

    def test_rsync_status_two_is_distinct_from_media_read_failure(self):
        message = ("Failed to install image: process ['rsync', '--stats', '/PRIVATE/', "
                   "'/mnt/sysroot'] exited with status 2")
        self.assertEqual(classify({"backendException": {"message": message}},
                                  "earlier rsync exited with status 23"), ("rsync-2", []))
        self.assertEqual(classify({}, message), ("rsync-2", []))
        self.assertEqual(classify({}, message + "3"), ("rsync-23", []))

    def test_no_raw_fallback_or_stack(self):
        exception = {"frontendException": {"message": "PRIVATE", "stack": "usb disconnect"}}
        self.assertEqual(classify(exception, ""), ("webui", []))
        self.assertEqual(classify({}, ""), ("unknown", []))
        self.assertEqual(classify({"backendException": {"message": "rsync (kod 23)"}}, ""),
                         ("rsync-23", []))
        self.assertEqual(classify({"backendException": {"message": "Storage error"}},
                                  "rsync: [receiver] No space left on device"),
                         ("storage", ["rsync-receiver", "disk-full"]))

    def test_untrusted_files_and_unexpected_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "anaconda.log"
            path.write_text("PRIVATE")
            link = path.with_suffix(".link")
            link.symlink_to(path)
            self.assertEqual(MODULE["log_tail"](link), "")
            self.assertEqual(MODULE["metadata"](path, r"[a-f0-9]{40}"), "unknown")
            pipe = path.with_suffix(".fifo")
            os.mkfifo(pipe)
            self.assertEqual(MODULE["log_tail"](pipe), "")


if __name__ == "__main__":
    unittest.main()
