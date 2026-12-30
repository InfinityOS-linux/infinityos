"""Simulate the hardware and boot files without loading drivers or sleeping."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/infinity-config/root/usr/share/infinityos"))
import config_tweaks as tweaks
import config_tweaks_nvidia as nv

POWER = """Runtime D3 status:          Enabled (fine-grained)
GPU Hardware Support:
 Video Memory Self Refresh: Supported
S0ix Power Management:
 Platform Support:          Supported
 Status:                    Disabled
"""


class SleepTests(unittest.TestCase):
    def put(self, name, data):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(data)
        return file

    def gpu(self, bdf, power):
        device = f"sys/bus/pci/devices/{bdf}"
        self.put(device + "/vendor", "0x10de")
        self.put(device + "/class", "0x030200")
        self.put(device + "/power/control", "auto")
        (self.root / device / "nvidia").mkdir()
        (self.root / device / "driver").symlink_to("nvidia")
        return self.put(f"proc/driver/nvidia/gpus/{bdf}/power", power)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / nv.CONFIG
        (self.root / "run").mkdir()
        self.put("proc/cmdline", "quiet")
        self.put("sys/class/dmi/id/chassis_type", "10")
        self.put("sys/power/mem_sleep", "[s2idle] deep")
        self.put("proc/driver/nvidia/params", "EnableS0ixPowerManagement: 0")
        self.power = self.gpu("0000:01:00.0", POWER)
        self.put(f"boot/initramfs-{os.uname().release}.img", "old")
        self.put(nv.SYNC.lstrip("/"), "stub").chmod(0o755)
        self.options = self.enterContext(patch.object(subprocess, "check_output", return_value=""))
        self.run = self.enterContext(patch.object(subprocess, "run"))

    def change(self, enabled):
        nv.change(enabled, tweaks.atomic_write, self.root)

    def test_enable_and_remove_even_after_driver_disappears(self):
        self.assertIs(nv.status(self.root), False)
        self.change(True)
        self.assertEqual(self.config.read_bytes(), nv.CONTENT)
        self.assertEqual(self.run.call_args_list, [
            call(["/usr/bin/dracut", "--regenerate-all", "--force", "--install", "/" + nv.CONFIG], check=True),
            call([nv.SYNC], check=True)])
        self.power.unlink()
        self.assertIs(nv.status(self.root), True)
        self.change(False)
        self.assertFalse(self.config.exists())
        self.assertNotIn("--install", self.run.call_args_list[-2].args[0])
        self.assertIsNone(nv.status(self.root))

    def test_exclude_incompatible_or_ambiguous_machines(self):
        for name, value in [
            ("sys/class/dmi/id/chassis_type", "3"), ("sys/power/mem_sleep", "s2idle [deep]"),
            ("proc/cmdline", "rd.live.image"), ("proc/cmdline", f"nvidia.{nv.OPTION}=0"),
            ("proc/driver/nvidia/params", "EnableS0ixPowerManagement: 1"),
            ("sys/bus/pci/devices/0000:01:00.0/power/control", "on"),
            ("sys/bus/pci/devices/0000:01:00.0/vendor", "0x8086"),
        ]:
            with self.subTest(name=name, value=value):
                original = (self.root / name).read_text()
                self.put(name, value)
                self.assertIsNone(nv.status(self.root))
                self.put(name, original)
        for key in ("Self Refresh: Supported", "Platform Support:          Supported",
                    "Enabled (fine-grained)", "Status:                    Disabled"):
            self.power.write_text(POWER.replace(key, "Not Supported"))
            self.assertIsNone(nv.status(self.root))
        self.power.write_text(POWER)
        self.gpu("0000:02:00.0", "")
        self.assertIsNone(nv.status(self.root))

    def test_foreign_settings_and_unmounted_efi_are_untouched(self):
        self.options.return_value = f"options nvidia other=1 {nv.OPTION}=0"
        self.assertIsNone(nv.status(self.root))
        self.options.return_value = ""
        self.put("etc/infinityos/refind-installed", "")
        with self.assertRaisesRegex(RuntimeError, "mounted"):
            self.change(True)
        self.put(nv.CONFIG, "custom")
        for value in (True, False):
            with self.assertRaisesRegex(RuntimeError, "settings changed"):
                self.change(value)
        self.assertEqual(self.config.read_text(), "custom")
        self.config.unlink()
        self.config.symlink_to(self.power)
        self.assertIsNone(nv.status(self.root))
        self.run.assert_not_called()

    def test_recover_after_efi_or_dracut_failure(self):
        self.run.side_effect = [None, OSError("ESP full"), None, None]
        with self.assertRaisesRegex(RuntimeError, "restored"):
            self.change(True)
        self.assertFalse(self.config.exists())
        self.assertEqual(self.run.call_count, 4)
        self.config.write_bytes(nv.CONTENT)
        self.run.side_effect = [subprocess.CalledProcessError(1, "dracut"), None, None]
        with self.assertRaisesRegex(RuntimeError, "restored"):
            self.change(False)
        self.assertEqual(self.config.read_bytes(), nv.CONTENT)
        self.run.side_effect = OSError("full")
        with self.assertRaisesRegex(RuntimeError, "before restarting"):
            self.change(False)

    def test_fixed_privileged_actions_and_cancellation(self):
        for enabled, action in ((True, "nvidia-enable"), (False, "nvidia-disable")):
            self.run.return_value.returncode = 0
            self.assertIn("Restart", tweaks.apply("nvidia", enabled))
            self.assertEqual(self.run.call_args.args[0],
                             ["pkexec", "/usr/bin/python3", "-Es", tweaks.HELPER, action])
            with patch.object(tweaks.os, "geteuid", return_value=1000), self.assertRaises(RuntimeError):
                tweaks.system_action(action)
            with patch.object(tweaks.os, "geteuid", return_value=0), patch.object(nv, "change") as change:
                tweaks.system_action(action)
                change.assert_called_once_with(enabled, tweaks.atomic_write)
        self.run.return_value.returncode = 126
        self.assertIn("approval", tweaks.apply("nvidia"))
