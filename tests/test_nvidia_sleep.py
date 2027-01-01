"""Simulate the hardware and boot files without loading drivers or sleeping."""
import os
from pathlib import Path
import runpy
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
        self.put("sys/class/dmi/id/sys_vendor", "LENOVO")
        self.put("sys/class/dmi/id/product_name", "83JC")
        self.put("sys/class/dmi/id/product_version", "LOQ 15ARP9")
        self.put("sys/class/nvme/nvme0/model", "SSD")
        self.put("etc/infinityos/refind-installed", "")
        self.cmdline = self.put("etc/kernel/cmdline", "root=UUID=test rw")
        self.put(nv.MENU.lstrip("/"), "stub").chmod(0o755)
        self.mount = self.enterContext(patch.object(Path, "is_mount", return_value=True))
        self.put("sys/power/mem_sleep", "[s2idle] deep")
        self.params = self.put("proc/driver/nvidia/params", "EnableS0ixPowerManagement: 0\nS0ixPowerManagementVideoMemoryThreshold: 256")
        self.power = self.gpu("0000:01:00.0", POWER)
        self.put(f"boot/initramfs-{os.uname().release}.img", "old")
        self.put(nv.SYNC.lstrip("/"), "stub").chmod(0o755)
        self.options = self.enterContext(patch.object(subprocess, "check_output", return_value=""))
        self.real_run = subprocess.run
        self.run = self.enterContext(patch.object(subprocess, "run"))

    def change(self, enabled):
        nv.change(enabled, tweaks.atomic_write, self.root)

    def test_enable_and_remove_even_after_driver_disappears(self):
        self.assertIs(nv.status(self.root), False)
        self.change(True)
        self.assertEqual(self.config.read_bytes(), nv.CONTENT)
        self.run.assert_called_once_with([nv.MENU], check=True)
        self.power.unlink()
        self.assertIs(nv.status(self.root), True)
        self.change(False)
        self.assertFalse(self.config.exists())
        self.assertEqual(self.run.call_args_list, [call([nv.MENU], check=True)] * 2)
        self.assertIsNone(nv.status(self.root))

    def test_exclude_incompatible_or_ambiguous_machines(self):
        self.put("sys/class/dmi/id/product_name", "83XX")
        for name, value in [
            ("sys/class/dmi/id/sys_vendor", "OTHER"), ("sys/class/dmi/id/product_version", "LOQ 15AHP9"), ("sys/power/mem_sleep", "s2idle [deep]"),
            ("proc/cmdline", "rd.live.image"), ("proc/cmdline", f"nvidia.{nv.OPTION}=0"),
            ("proc/driver/nvidia/params", "EnableS0ixPowerManagement: 1"),
            ("proc/cmdline", "pcie_ports=compat"), ("etc/kernel/cmdline", "pcie_aspm=force"),
            ("etc/kernel/cmdline", "nvme_core.default_ps_max_latency_us=1000"),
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
        self.options.return_value = f"options nvidia {nv.LIMIT}=512"
        self.assertIsNone(nv.status(self.root))
        self.options.return_value = ""
        self.mount.return_value = False
        with self.assertRaisesRegex(RuntimeError, "mounted"):
            self.change(True)
        self.mount.return_value = True
        (self.root / "system-update").symlink_to("pending")
        with self.assertRaisesRegex(RuntimeError, "pending"):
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

    def test_do_not_claim_an_existing_manual_configuration(self):
        self.cmdline.write_text("root=UUID=test " + " ".join(f"{k}={v}" for k, v in nv.OPTIONS.items()))
        self.assertIsNone(nv.status(self.root))
        with self.assertRaises(RuntimeError):
            self.change(True)
        self.run.assert_not_called()

    def test_recover_after_menu_failure(self):
        self.run.side_effect = [OSError("ESP full"), None]
        with self.assertRaisesRegex(RuntimeError, "restored"):
            self.change(True)
        self.assertFalse(self.config.exists())
        self.assertEqual(self.run.call_count, 2)
        self.config.write_bytes(nv.CONTENT)
        self.run.side_effect = [subprocess.CalledProcessError(1, nv.MENU), None]
        with self.assertRaisesRegex(RuntimeError, "restored"):
            self.change(False)
        self.assertEqual(self.config.read_bytes(), nv.CONTENT)
        self.run.side_effect = OSError("full")
        with self.assertRaisesRegex(RuntimeError, "before restarting"):
            self.change(False)

    def test_fixed_privileged_actions_and_cancellation(self):
        for enabled, action in ((True, "loq-enable"), (False, "loq-disable")):
            self.run.return_value.returncode = 0
            self.assertIn("Restart", tweaks.apply("nvidia", enabled))
            self.assertEqual(self.run.call_args.args[0],
                             ["pkexec", "/usr/bin/python3", "-Es", tweaks.HELPER, action])
            with patch.object(tweaks.os, "geteuid", return_value=1000), self.assertRaises(RuntimeError):
                tweaks.system_action(action)
            with patch.object(tweaks.os, "geteuid", return_value=0), patch.object(nv, "change") as change:
                tweaks.system_action(action)
                change.assert_called_once_with(enabled, tweaks.atomic_write, legacy=False)
        self.run.return_value.returncode = 126
        self.assertIn("approval", tweaks.apply("nvidia"))

    def test_move_from_battery_test_preserves_previous_s0ix_setting(self):
        old = self.put(nv.LEGACY, nv.LEGACY_CONTENT.decode())
        self.options.return_value = f"options nvidia {nv.OPTION}=1"
        self.put("proc/cmdline", "quiet pcie_aspm=off nvme_core.default_ps_max_latency_us=0 "
                 "nvidia.NVreg_S0ixPowerManagementVideoMemoryThreshold=8192")
        self.params.write_text("EnableS0ixPowerManagement: 1\nS0ixPowerManagementVideoMemoryThreshold: 8192")
        self.power.write_text(POWER.replace("Disabled", "Enabled"))
        self.assertIs(nv.status(self.root), False)
        self.change(True)
        self.change(False)
        self.assertEqual(old.read_bytes(), nv.LEGACY_CONTENT)
        self.assertIs(nv.status(self.root), False)
        (self.root / "sys/class/nvme/nvme0").rename(self.root / "ssd")
        with self.assertRaisesRegex(RuntimeError, "settings changed"):
            self.change(True)

    def test_retired_tweak_only_allows_removal_and_recovers_dracut_failure(self):
        old = self.put(nv.LEGACY, nv.LEGACY_CONTENT.decode())
        self.put("sys/class/dmi/id/sys_vendor", "OTHER")
        self.assertIsNone(nv.status(self.root))
        self.assertTrue(nv.legacy_enabled(self.root))
        with self.assertRaises(RuntimeError):
            nv.change(True, tweaks.atomic_write, self.root, legacy=True)
        with patch.object(tweaks.os, "geteuid", return_value=0), self.assertRaises(ValueError):
            tweaks.system_action("nvidia-enable")
        self.run.side_effect = [OSError("full"), None, None]
        with self.assertRaisesRegex(RuntimeError, "restored"):
            nv.change(False, tweaks.atomic_write, self.root, legacy=True)
        self.assertEqual(old.read_bytes(), nv.LEGACY_CONTENT)
        self.assertEqual(self.run.call_args_list[-2].args[0][-2:], ["--install", "/" + nv.LEGACY])
        self.run.side_effect = None
        nv.change(False, tweaks.atomic_write, self.root, legacy=True)
        self.assertFalse(old.exists())
        self.assertFalse(nv.legacy_enabled(self.root))
        old.write_text("custom")
        with self.assertRaises(RuntimeError):
            nv.change(False, tweaks.atomic_write, self.root, legacy=True)
        self.assertEqual(old.read_text(), "custom")

    def test_normal_boot_options_survive_refresh_and_leave_recovery_intact(self):
        esp = self.root / "boot/efi"
        self.put("boot/efi/EFI/refind/infinity-theme/icons/os_infinityos_steam.png", "icon")
        self.put("boot/efi/os/vmlinuz-7.3.11", "kernel")
        self.put("boot/efi/os/initramfs-7.3.11.img", "initrd")
        self.put("tv/steam", "enabled")
        self.cmdline.write_text("root=UUID=test rw pcie_aspm=off")
        render = runpy.run_path(str(ROOT / "installer/beta/secure/infinityos-signed-menu"))["render"]

        def menus():
            self.real_run(["bash", ROOT / "root" / nv.MENU.lstrip("/"), esp, self.cmdline,
                           self.root / "ready", self.root / "tv", self.root / "next", self.config], check=True)
            regular = (esp / "EFI/refind/refind.conf").read_text()
            self.assertEqual(regular, (esp / "EFI/BOOT/refind.conf").read_text())
            return regular, render(regular, esp)

        original = menus()
        self.change(True)
        for before, after in zip(original, menus()):
            normal, rescue = after.split("Recovery", 1)
            self.assertEqual(before.split("Recovery", 1)[1], rescue)
            for key, value in nv.OPTIONS.items():
                self.assertEqual(normal.count(f"{key}={value}"), 2)
        self.change(False)
        self.assertEqual(menus(), original)
        self.config.write_text("init=/bin/sh")
        self.assertEqual(menus(), original)
        self.config.unlink()
        self.change(True)
        self.put("boot/efi/os/vmlinuz-7.3.12", "kernel")
        self.put("boot/efi/os/initramfs-7.3.12.img", "initrd")
        for menu in menus():
            self.assertIn("vmlinuz-7.3.12", menu)
            self.assertIn(nv.LIMIT + "=8192", menu.split("7.3.12", 1)[1])
