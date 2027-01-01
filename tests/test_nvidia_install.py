import importlib.machinery
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "root/usr/libexec/infinityos-install-nvidia"
CATALOG = ROOT / "root/usr/share/infinityos/nvidia-legacy-gpus.json"
LOADER = importlib.machinery.SourceFileLoader("infinityos_install_nvidia", str(SOURCE))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
installer = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(installer)


def card(sysfs, name, device, boot=False):
    slot = sysfs / name
    slot.mkdir()
    (slot / "vendor").write_text("0x10de\n")
    (slot / "class").write_text("0x030000\n")
    (slot / "device").write_text(f"0x{device}\n")
    (slot / "boot_vga").write_text("1\n" if boot else "0\n")


class NvidiaInstallerTests(unittest.TestCase):
    def test_official_pci_catalog_selects_each_driver_branch(self):
        data = json.loads(CATALOG.read_text())
        for device, branch in (("1E84", "current"), ("1B80", "580"),
                               ("0FC6", "470"), ("06C0", "390")):
            with self.subTest(device=device):
                self.assertEqual(installer.driver_branch([(device, True)], data), branch)
        self.assertEqual(installer.driver_branch([], data), "none")
        self.assertEqual(installer.driver_branch([("0020", True)], data), "unsupported")

    def test_droidloom_setup_checks_secure_boot_and_avoids_driver_removals(self):
        catalog = CATALOG.read_text()
        with patch.object(Path, 'read_bytes', return_value=b'attr\x01') as firmware, \
             patch.object(Path, 'read_text', return_value=catalog), \
             patch.object(Path, 'is_mount', return_value=True), patch.object(Path, 'exists', return_value=False), \
             patch.object(installer, 'detected_cards', return_value=[('25A2', False)]) as cards, \
             patch.object(installer, 'dnf', return_value=True) as dnf, \
             patch.object(installer, 'prepare_boot', return_value=True) as boot:
            with self.assertRaisesRegex(RuntimeError, 'Secure Boot'):
                installer.prepare_droidloom()
            dnf.assert_not_called()
            firmware.return_value = b'attr\x00'
            installer.prepare_droidloom()
            dnf.assert_called_once_with(Path('/'), 'install', *installer.CURRENT,
                                        'xorg-x11-drv-nvidia-cuda')
            boot.assert_called_once_with(Path('/'))
            cards.return_value = [('1B80', True)]
            installer.prepare_droidloom()
            dnf.assert_called_with(Path('/'), 'install', 'akmod-nvidia-580xx',
                                   'xorg-x11-drv-nvidia-580xx', 'xorg-x11-drv-nvidia-580xx-cuda')
            cards.return_value = [('0FC6', False)]
            with self.assertRaisesRegex(RuntimeError, '555'):
                installer.prepare_droidloom()
            self.assertEqual(dnf.call_count, 2)

    def test_boot_gpu_is_selected_when_more_than_one_nvidia_card_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            sysfs = Path(directory)
            card(sysfs, "0000:01:00.0", "1B80")
            card(sysfs, "0000:02:00.0", "1E84", boot=True)
            self.assertEqual(installer.detected_cards(sysfs)[0], ("1E84", True))

    def test_driver_install_and_setup_update_select_matching_smi(self):
        spec = (ROOT / 'packages/infinity-setup/infinity-setup.spec').read_text()
        recommends = {line.split(':', 1)[1].strip() for line in spec.splitlines()
                      if line.startswith('Recommends:') and 'nvidia' in line}
        expected = set()
        for device, branch in (('1E84', 'current'), ('1B80', '580'), ('0FC6', '470'), ('06C0', '390')):
            with self.subTest(branch=branch), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                sysfs = root / 'sys'
                sysfs.mkdir()
                card(sysfs, '0000:01:00.0', device, boot=True)
                suffix = '' if branch == 'current' else f'-{branch}xx'
                driver = 'xorg-x11-drv-nvidia' + suffix
                expected.add(f'({driver}-cuda if {driver})')
                with patch.object(installer, 'installed', return_value=False), \
                     patch.object(installer, 'dnf', return_value=True) as dnf, \
                     patch.object(installer, 'prepare_boot', return_value=True):
                    self.assertTrue(installer.configure(root, sysfs, CATALOG))
                dnf.assert_called_once_with(root, 'install', '--allowerasing',
                                            'akmod-nvidia' + suffix, driver, driver + '-cuda')
                self.assertEqual((root / installer.MARKER).read_text(), branch + '\n')
        self.assertEqual(recommends, expected)

    def test_existing_driver_only_adds_missing_smi_and_retries_safely(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sysfs = root / "sys"
            sysfs.mkdir()
            card(sysfs, "0000:01:00.0", "1B80", boot=True)
            tools = "xorg-x11-drv-nvidia-580xx-cuda"
            with patch.object(installer, "installed", side_effect=lambda _, name: name != tools) as installed, \
                 patch.object(installer, "dnf", side_effect=[False, True]) as dnf, \
                 patch.object(installer, "prepare_boot", return_value=True) as boot:
                self.assertFalse(installer.configure(root, sysfs, CATALOG))
                dnf.assert_called_once_with(root, "install", tools)
                boot.assert_not_called()
                self.assertFalse((root / installer.MARKER).exists())
                self.assertTrue(installer.configure(root, sysfs, CATALOG))
                dnf.assert_called_with(root, "install", tools)
                installed.side_effect = None
                installed.return_value = True
                self.assertTrue(installer.configure(root, sysfs, CATALOG))
                self.assertEqual(dnf.call_count, 2)
            self.assertEqual((root / installer.MARKER).read_text(), "580\n")

    def test_failed_legacy_download_removes_incompatible_driver_for_nouveau(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sysfs = root / "sys"
            sysfs.mkdir()
            card(sysfs, "0000:01:00.0", "0FC6", boot=True)
            with patch.object(installer, "installed", side_effect=lambda _, package: package in installer.CURRENT), \
                 patch.object(installer, "dnf", side_effect=(False, True)) as dnf:
                self.assertFalse(installer.configure(root, sysfs, CATALOG))
            self.assertEqual(dnf.call_args_list[1].args[1:],
                             ("remove", "akmod-nvidia", "xorg-x11-drv-nvidia"))
            self.assertFalse((root / installer.MARKER).exists())

    def boot_fixture(self, root):
        for name in ("usr/lib/modules/target-kernel/vmlinuz",
                     "usr/src/kernels/target-kernel/Makefile",
                     "boot/initramfs-target-kernel.img",
                     "boot/efi/os/initramfs-target-kernel.img"):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("old")

    def test_prepares_target_kernel_and_refreshes_esp_after_dracut(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.boot_fixture(root)
            def run(command, **kwargs):
                if command[2] == "dracut":
                    (root / "boot/initramfs-target-kernel.img").write_text("nvidia")
            with patch.object(installer.subprocess, "run", side_effect=run) as commands:
                self.assertTrue(installer.prepare_boot(root))
            calls = [c.args[0][2:] for c in commands.call_args_list]
            self.assertEqual(calls[0], ["akmods", "--force", "--kernels", "target-kernel"])
            self.assertEqual(calls[1], ["depmod", "-a", "target-kernel"])
            self.assertEqual(calls[2], ["modinfo", "-k", "target-kernel", "nvidia"])
            self.assertEqual(calls[-1][0], "dracut")
            self.assertIn("--omit-drivers", calls[-1])
            self.assertEqual((root / "boot/efi/os/initramfs-target-kernel.img").read_text(), "nvidia")

    def test_build_verification_or_dracut_failure_does_not_publish_esp(self):
        for failed in ("akmods", "modinfo", "dracut"):
            with self.subTest(failed=failed), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.boot_fixture(root)
                def run(command, **kwargs):
                    if command[2] == failed:
                        raise subprocess.CalledProcessError(1, command)
                with patch.object(installer.subprocess, "run", side_effect=run):
                    self.assertFalse(installer.prepare_boot(root))
                self.assertEqual((root / "boot/efi/os/initramfs-target-kernel.img").read_text(), "old")

    def test_missing_kernel_or_headers_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertFalse(installer.prepare_boot(root))
            self.boot_fixture(root)
            (root / "usr/src/kernels/target-kernel/Makefile").unlink()
            with patch.object(installer, "dnf", return_value=False) as dnf:
                self.assertFalse(installer.prepare_boot(root))
            self.assertEqual(dnf.call_args.args[1:], ("install", "kernel-devel-target-kernel"))

    def test_old_ready_marker_cannot_skip_failed_boot_preparation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sysfs = root / "sys"
            sysfs.mkdir()
            card(sysfs, "0000:01:00.0", "1E84", boot=True)
            marker = root / installer.MARKER
            marker.parent.mkdir(parents=True)
            marker.write_text("current\n")
            with patch.object(installer, "installed", return_value=True), \
                 patch.object(installer, "prepare_boot", return_value=False) as prepare:
                self.assertFalse(installer.configure(root, sysfs, CATALOG))
            prepare.assert_called_once_with(root)
            self.assertFalse(marker.exists())

    def test_chroma_install_does_not_require_a_network_driver_download(self):
        self.assertNotIn("NVIDIA_POST_EOF", (ROOT / "config.sh").read_text())
        deploy = (ROOT / "installer/beta/deploy").read_text()
        self.assertNotIn("infinityos-install-nvidia", deploy)
        self.assertNotIn("infinityos-nvidia-retry.service", deploy)

    def test_non_nvidia_machine_does_not_install_driver(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sysfs = root / "sys"
            sysfs.mkdir()
            with patch.object(installer, "installed", return_value=False), \
                 patch.object(installer, "dnf", return_value=True) as dnf:
                self.assertTrue(installer.configure(root, sysfs, CATALOG))
            dnf.assert_not_called()
            self.assertEqual((root / installer.MARKER).read_text(), "none\n")


if __name__ == "__main__":
    unittest.main()
