import hashlib
import shutil
import os
import subprocess
import struct
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "root/usr/libexec/infinityos-refind-config"
INSTALL = ROOT / "root/usr/libexec/infinityos-refind-install"
THEME = ROOT / "root/usr/share/infinityos/refind-theme/theme.conf"


class RefindConfigTests(unittest.TestCase):
    def test_usb_gamepad_driver_and_default_controls(self):
        drivers = ROOT / "root/usr/share/infinityos/efi-drivers"
        for arch, machine, digest in (
            ("x64", 0x8664, "9651e547d2842369e69776ce5fd51e5a2562268af91ca3ccfb80bf3f492d14a2"),
            ("aa64", 0xaa64, "1f8b022b610889160e2b6f475c22d95e50e71a836e228fc1f7c132720377c93d"),
        ):
            with self.subTest(arch=arch):
                data = (drivers / arch / "UsbXbox360Dxe.efi").read_bytes()
                self.assertEqual(data[:2], b"MZ")
                pe_offset = struct.unpack_from("<I", data, 0x3c)[0]
                self.assertEqual(data[pe_offset:pe_offset + 4], b"PE\0\0")
                self.assertEqual(struct.unpack_from("<H", data, pe_offset + 4)[0], machine)
                self.assertEqual(struct.unpack_from("<H", data, pe_offset + 24 + 68)[0], 11)
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
        config = (drivers / "config.ini").read_text()
        for mapping in ("ButtonDpadUp=KeyUp", "ButtonDpadDown=KeyDown",
                        "ButtonDpadLeft=KeyLeft", "ButtonDpadRight=KeyRight",
                        "LeftStickMode=Keys", "ButtonA=KeyEnter"):
            self.assertIn(mapping, config)

    def test_usb_gamepad_driver_is_installed_for_both_x64_boot_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            esp = root / "esp"
            (source / "usr/share/rEFInd/refind").mkdir(parents=True)
            def fixture(machine):
                data = bytearray(512)
                data[:2] = b'MZ'
                struct.pack_into('<I', data, 0x3c, 128)
                data[128:132] = b'PE\0\0'
                struct.pack_into('<H', data, 132, machine)
                struct.pack_into('<H', data, 152, 0x20b)
                data.extend('Boot %s from %s\0'.encode('utf-16-le'))
                return data
            (source / "usr/share/rEFInd/refind/refind_x64.efi").write_bytes(fixture(0x8664))
            (source / "usr/libexec").mkdir(parents=True)
            shutil.copy2(ROOT / "root/usr/libexec/infinityos-refind-short-labels",
                         source / "usr/libexec/infinityos-refind-short-labels")
            theme = source / "usr/share/infinityos/refind-theme"
            (theme / "icons").mkdir(parents=True)
            for name in ("", "_recovery", "_esde", "_steam"):
                (theme / "icons" / f"os_infinityos{name}.png").write_bytes(b"icon")
            (theme / "theme.conf").write_text("big_icon_size 128\n")
            drivers = source / "usr/share/infinityos/efi-drivers"
            for arch in ("x64", "aa64"):
                driver = drivers / arch / "UsbXbox360Dxe.efi"
                driver.parent.mkdir(parents=True)
                driver.write_bytes(f"MZtest-driver-{arch}".encode())
            (drivers / "config.ini").write_text(
                "LeftStickMode=Keys\nButtonA=KeyEnter\n")
            (esp / "EFI").mkdir(parents=True)
            bindir = root / "bin"
            bindir.mkdir()
            uname = bindir / "uname"
            uname.write_text("#!/bin/sh\necho x86_64\n")
            uname.chmod(0o755)
            env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}",
                   "INFINITYOS_ROOT": str(source)}
            subprocess.run(["bash", str(INSTALL), str(esp)], check=True, env=env)
            for path in ("refind", "BOOT"):
                target = esp / "EFI" / path / "drivers_x64/UsbXbox360Dxe.efi"
                self.assertEqual(target.read_bytes(),
                                 (drivers / "x64/UsbXbox360Dxe.efi").read_bytes())
            config = esp / "EFI/Xbox360/config.ini"
            content = config.read_text()
            self.assertIn("LeftStickMode=Keys", content)
            self.assertIn("ButtonA=KeyEnter", content)
            config.write_text("# custom mapping\n")
            subprocess.run(["bash", str(INSTALL), str(esp)], check=True, env=env)
            self.assertEqual(config.read_text(), "# custom mapping\n")
            (source / "usr/share/rEFInd/refind/refind_aa64.efi").write_bytes(fixture(0xaa64))
            uname.write_text("#!/bin/sh\necho aarch64\n")
            arm_esp = root / "arm-esp"
            (arm_esp / "EFI").mkdir(parents=True)
            subprocess.run(["bash", str(INSTALL), str(arm_esp)], check=True, env=env)
            for path in ("refind", "BOOT"):
                target = arm_esp / "EFI" / path / "drivers_aa64/UsbXbox360Dxe.efi"
                self.assertEqual(target.read_bytes(),
                                 (drivers / "aa64/UsbXbox360Dxe.efi").read_bytes())
            self.assertFalse((arm_esp / "EFI/BOOT/drivers_x64").exists())

    def test_shared_theme_hides_optional_firmware_tool_row(self):
        theme = THEME.read_text()
        self.assertEqual([line for line in theme.splitlines() if line.startswith("showtools")],
                         ["showtools"])
        self.assertIn("include infinity-theme/theme.conf", CONFIG.read_text())
        self.assertIn("include infinity-theme/theme.conf",
                      (ROOT / "scripts/finalize-infinity-iso").read_text())

    def test_installed_menu_has_single_tool_set_and_diagnostic_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            esp = root / "esp"
            (esp / "EFI/refind").mkdir(parents=True)
            (esp / "os").mkdir()
            (esp / "os/vmlinuz-6.0.test").write_bytes(b"kernel")
            (esp / "os/initramfs-6.0.test.img").write_bytes(b"initrd")
            cmdline = root / "cmdline"
            cmdline.write_text("root=UUID=test rootflags=subvol=root rw\n")
            subprocess.run(["bash", str(CONFIG), str(esp), str(cmdline),
                            str(root / "no-backups-marker")], check=True)
            menu = (esp / "EFI/refind/refind.conf").read_text()
            self.assertEqual(menu, (esp / "EFI/BOOT/refind.conf").read_text())
            self.assertNotIn("showtools", menu)
            system, diagnostics = menu.split('menuentry "Recovery"', 1)
            diagnostics, recovery = diagnostics.split('menuentry "Backups"', 1)
            self.assertIn("graphics on", system)
            self.assertIn(" quiet rhgb ", system)
            self.assertIn("graphics off", diagnostics)
            self.assertIn("graphics off", recovery)
            self.assertIn("loglevel=3", system)
            self.assertIn("rd.systemd.show_status=false", system)
            self.assertNotIn(" quiet", diagnostics)
            self.assertIn("rd.systemd.show_status=true", diagnostics)
            self.assertIn("plymouth.enable=0 rd.debug", diagnostics)
            self.assertNotIn("loglevel=3", recovery)
            self.assertIn("plymouth.enable=0", recovery)
            self.assertIn("small_icon_size 32", THEME.read_text())
            self.assertIn("big_icon_size 128", THEME.read_text())
            self.assertIn("max_tags 3", THEME.read_text())
            self.assertIn("use_graphics_for linux", THEME.read_text())

    def test_kernel_updates_keep_one_launch_entry_in_both_efi_menus(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            kernels = root / "os"
            kernels.mkdir()
            (root / "EFI/refind").mkdir(parents=True)
            cmdline = root / "cmdline"
            cmdline.write_text("root=UUID=test rw\n")
            command = [CONFIG, root, cmdline, root / "marker", root / "modes", root / "next"]
            def check_menu(current, older):
                subprocess.run(command, check=True)
                primary = (root / "EFI/refind/refind.conf").read_text()
                self.assertEqual(primary, (root / "EFI/BOOT/refind.conf").read_text())
                self.assertEqual([line for line in primary.splitlines() if line.startswith("menuentry ")],
                                 ['menuentry "Launch system" {', 'menuentry "Recovery" {', 'menuentry "Backups" {'])
                system, recovery = primary.split('menuentry "Recovery"')
                default = system.split("submenuentry")[0]
                self.assertIn(f"loader /os/vmlinuz-{current}\n", default)
                self.assertIn(f"initrd /os/initramfs-{current}.img\n", default)
                self.assertEqual(system.count("submenuentry"), len(older))
                for version in older:
                    self.assertIn(f'submenuentry "Kernel {version}" {{\n'
                                  f'        loader /os/vmlinuz-{version}\n'
                                  f'        initrd /os/initramfs-{version}.img\n', system)
                self.assertEqual(recovery.count(f"loader /os/vmlinuz-{current}\n"), 2)
                return primary

            for version in ("7.3.8", "7.3.9", "7.3.10"):
                (kernels / f"vmlinuz-{version}").write_bytes(b"kernel")
                (kernels / f"initramfs-{version}.img").write_bytes(b"initrd")
            (kernels / "vmlinuz-7.3.11").write_bytes(b"incomplete update")
            (root / "EFI/refind/refind.conf").write_text('menuentry "Launch system (2)" {}\n')
            self.assertNotIn("7.3.11", check_menu("7.3.10", ["7.3.9", "7.3.8"]))
            (kernels / "initramfs-7.3.11.img").write_bytes(b"initrd")
            check_menu("7.3.11", ["7.3.10", "7.3.9", "7.3.8"])
            (kernels / "vmlinuz-7.3.11").unlink()
            self.assertNotIn("7.3.11", check_menu("7.3.10", ["7.3.9", "7.3.8"]))

    def test_infinity_boot_icons_match_their_native_menu_size(self):
        icons = ROOT / "root/usr/share/infinityos/refind-theme/icons"
        spec = (ROOT / "packages/infinity-setup/infinity-setup.spec").read_text()
        staging = (ROOT / "packages/build-rpm.sh").read_text()
        self.assertIn("/usr/share/infinityos/refind-theme/theme.conf", spec)
        self.assertIn("os_infinityos*.png", staging)
        self.assertIn("%posttrans", spec)
        self.assertIn("/boot/efi/EFI/refind/infinity-theme", spec)
        self.assertIn("/boot/efi/EFI/BOOT/infinity-theme", spec)
        for suffix in ("", "_check", "_live", "_recovery", "_safe", "_esde", "_steam"):
            with self.subTest(suffix=suffix):
                self.assertIn(f"/usr/share/infinityos/refind-theme/icons/os_infinityos{suffix}.png", spec)
                data = (icons / f"os_infinityos{suffix}.png").read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(struct.unpack(">II", data[16:24]), (128, 128))
                self.assertEqual(data[25], 6)

        for direction in ("left", "right"):
            with self.subTest(direction=direction):
                name = f"arrow_{direction}.png"
                self.assertIn(f"/usr/share/infinityos/refind-theme/icons/{name}", spec)
                self.assertIn("arrow_*.png", staging)
                self.assertIn("icons/arrow_*.png", spec)
                data = (icons / name).read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(struct.unpack(">II", data[16:24]), (48, 48))
                self.assertEqual(data[25], 6)

    def test_tv_entries_only_exist_for_enabled_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            esp = root / "esp"
            icons = esp / "EFI/refind/infinity-theme/icons"
            icons.mkdir(parents=True)
            (esp / "os").mkdir()
            (esp / "os/vmlinuz-6.0.test").write_bytes(b"kernel")
            (esp / "os/initramfs-6.0.test.img").write_bytes(b"initrd")
            for mode in ("esde", "steam"):
                (icons / f"os_infinityos_{mode}.png").write_bytes(b"icon")
            modes = root / "tv-modes"
            modes.mkdir()
            (modes / "esde").write_text("1000\n")
            next_mode = root / "next-mode"
            cmdline = root / "cmdline"
            cmdline.write_text("root=UUID=test rw quiet\n")
            command = ["bash", str(CONFIG), str(esp), str(cmdline),
                       str(root / "no-backups-marker"), str(modes), str(next_mode)]
            subprocess.run(command, check=True)
            menu = (esp / "EFI/refind/refind.conf").read_text()
            self.assertIn('default_selection "Launch system"', menu)
            self.assertIn('menuentry "Emulation"', menu)
            self.assertIn('systemd.unit=infinityos-tv@esde.target', menu)
            self.assertNotIn('menuentry "Steam"', menu)
            next_mode.write_text("esde\n")
            subprocess.run(command, check=True)
            self.assertIn('default_selection "Emulation"',
                          (esp / "EFI/refind/refind.conf").read_text())
            next_mode.write_text("steam\n")
            subprocess.run(command, check=True)
            self.assertIn('default_selection "Launch system"',
                          (esp / "EFI/refind/refind.conf").read_text())
            (modes / "steam").write_text("1000\n")
            subprocess.run(command, check=True)
            menu = (esp / "EFI/refind/refind.conf").read_text()
            self.assertIn('default_selection "Steam"', menu)
            self.assertIn('systemd.unit=infinityos-tv@steam.target', menu)
            self.assertEqual(
                [line for line in menu.splitlines() if line.startswith("menuentry ")],
                ['menuentry "Launch system" {', 'menuentry "Emulation" {',
                 'menuentry "Steam" {', 'menuentry "Recovery" {',
                 'menuentry "Backups" {'],
            )
            self.assertEqual(menu, (esp / "EFI/BOOT/refind.conf").read_text())
            next_mode.unlink()
            subprocess.run(command, check=True)
            self.assertIn('default_selection "Launch system"',
                          (esp / "EFI/refind/refind.conf").read_text())
            (modes / "esde").unlink()
            subprocess.run(command, check=True)
            self.assertNotIn('menuentry "Emulation"',
                             (esp / "EFI/refind/refind.conf").read_text())


if __name__ == "__main__":
    unittest.main()
