"""Keep the live installer bootable and publish rEFInd media."""

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from struct import unpack


REPO = Path(__file__).resolve().parents[1]


class LiveBootContractTests(unittest.TestCase):
    def test_disk_profile_does_not_request_grub_firmware_packages(self):
        boot = ET.parse(REPO / "components/boot.xml").getroot()
        profile = boot.find("./profiles/profile[@name='InfinityBootDiskCore']")
        requirements = {item.get("profile") for item in profile.findall("requires")}
        self.assertIn("InfinityBootCore", requirements)
        self.assertNotIn("BootCore", requirements)
        image = boot.find("./preferences[@profiles='InfinityBootDiskCore']/type")
        self.assertEqual(image.find("bootloader").get("name"), "custom")
        packages = [
            package.get("name")
            for group in boot.findall("./packages")
            if "InfinityBootCore" in group.get("profiles", "").split(",")
            for package in group.findall("package")
        ]
        self.assertFalse(any(name.startswith("grub2-") for name in packages))
        self.assertNotIn("systemd-boot-unsigned", packages)

    def test_infinity_live_profile_uses_supported_iso_bootloader(self):
        workstation = ET.parse(REPO / "teams/workstation.xml").getroot()
        profile = workstation.find("./profiles/profile[@name='Infinity-GNOME-Live']")
        requirements = {item.get("profile") for item in profile.findall("requires")}
        self.assertIn("LiveInstall", requirements)

        live = ET.parse(REPO / "components/liveinstall.xml").getroot()
        preferences = live.findall("./preferences[@profiles='LiveInstall']")
        self.assertTrue({"x86_64", "aarch64"}.issubset({item.get("arch") for item in preferences}))
        for item in preferences:
            if item.get("arch") not in ("x86_64", "aarch64"):
                continue
            image = item.find("type")
            self.assertEqual(image.get("firmware"), "uefi")
            self.assertLessEqual(int(image.get("efifatimagesize")), 31)
            self.assertEqual(image.find("bootloader").get("name"), "grub2")
            # KIWI composes with GRUB, then the ISO finalizer replaces its
            # EFI boot image with rEFInd before release.
            self.assertNotIn("inst.sdboot", image.get("kernelcmdline", ""))

    def test_installer_must_report_failed_conversion(self):
        setup = (REPO / "config.sh").read_text()
        self.assertIn("%post --erroronfail --log=/var/log/infinityos-boot-install.log", setup)
        # Anaconda's automatic partitioning omits the ESP when its bootloader
        # is disabled, so conversion must run after normal UEFI partitioning.
        self.assertNotIn("bootloader --location=none", setup)
        verifier = (REPO / "scripts/verify-infinity-iso").read_text()
        self.assertIn("if grep -Fqx 'bootloader --location=none'", verifier)
        self.assertIn("cat >> /usr/share/anaconda/interactive-defaults.ks <<'BOOT_POST_EOF'", setup)
        self.assertIn('rpm -e "${legacy_packages[@]}"', setup)
        self.assertIn("Unexpected Anaconda packages on x64", verifier)
        self.assertNotIn("cat > /usr/share/anaconda/post-scripts/91-infinityos-boot.ks", setup)
        self.assertNotIn("Infinity OS boot setup deferred to first boot", setup)

    def test_installer_creates_branded_efi_directory(self):
        setup = (REPO / "config.sh").read_text()
        self.assertIn('EFI_HOME=$2', setup)
        self.assertIn('mkdir -p "$EFI_HOME"', setup)

    def test_boot_entry_reads_partition_number_without_padding(self):
        installer = (REPO / "root/usr/libexec/infinityos-refind-install").read_text()
        self.assertIn('lsblk -dnro PARTN "$esp_device"', installer)

    def test_live_installer_keeps_dock_active(self):
        setup = (REPO / "config.sh").read_text()
        self.assertIn("installer_desktop=/usr/share/applications/liveinst.desktop", setup)
        self.assertIn("grep -qx 'Exec=liveinst'", setup)
        self.assertIn("Exec=/usr/libexec/infinityos-liveinst", setup)
        self.assertIn("Icon=infinity-installer", setup)
        icon = REPO / "root/usr/share/icons/hicolor/256x256/apps/infinity-installer.png"
        self.assertTrue(icon.is_file())
        data = icon.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(unpack(">II", data[16:24]), (256, 256))
        self.assertEqual(data[25], 6)  # RGBA
        self.assertNotIn("disable-user-extensions", setup)
        self.assertTrue((REPO / "root/usr/libexec/infinityos-liveinst").is_file())
        defaults = (REPO / "root/usr/share/infinityos/gnome-defaults").read_text()
        favorites = defaults.split("favorite-apps=", 1)[1].splitlines()[0]
        self.assertNotIn("com.infinityos.GhosTTY.desktop", favorites)
        self.assertIn("dash2dock-animated@infinityos.org", defaults)

    def test_horizon_welcome_frames_are_small_and_animate(self):
        theme = REPO / "root/usr/share/plymouth/themes/infinityos"
        frames = sorted(theme.glob("horizon-*.png"))
        self.assertEqual({p.name for p in frames}, {f"horizon-{i}.png" for i in range(90)})
        self.assertLess(sum(p.stat().st_size for p in frames), 6 * 1024 * 1024)
        for path in frames:
            data = path.read_bytes()
            self.assertEqual(unpack(">II", data[16:24]), (480, 270))
            self.assertEqual(data[25], 6)
        self.assertNotEqual((theme / "horizon-0.png").read_bytes(),
                            (theme / "horizon-89.png").read_bytes())

    def test_boot_animation_fits_initramfs_and_ships_with_updates(self):
        theme = REPO / "root/usr/share/plymouth/themes/infinityos"
        frames = list(theme.glob("boot-*.png"))
        self.assertEqual(len(frames), 180)
        self.assertLess(sum(p.stat().st_size for p in frames), 6 * 1024 * 1024)
        for i in range(180):
            data = (theme / f"boot-{i}.png").read_bytes()
            self.assertEqual(unpack(">II", data[16:24]), (700, 32 if i < 60 else 240))
            self.assertEqual(data[25], 3)  # indexed PNG
        self.assertIn("boot-*.png", (REPO / "packages/build-rpm.sh").read_text())
        self.assertIn("/usr/share/plymouth/themes/infinityos/boot-*.png",
                      (REPO / "packages/infinity-updater/infinity-updater.spec").read_text())
        script = (theme / "infinityos.script").read_text()
        for callback in ("Password", "Question", "Normal"):
            self.assertIn(f"SetDisplay{callback}Function", script)
        self.assertFalse(list(theme.glob("throbber-*.png")))

    def test_live_boot_has_quiet_default_and_visible_diagnostics(self):
        finalizer = (REPO / "scripts/finalize-infinity-iso").read_text()
        self.assertIn("rd.systemd.show_status=false", finalizer)
        self.assertIn('menuentry "Recovery"', finalizer)
        self.assertEqual(finalizer.count('rd.infinityos.recovery='), 1)
        recovery = finalizer.split('menuentry "Advanced Recovery Install" {')[1].split('}')[0]
        self.assertIn('rd.live.image rd.infinityos.recovery=$root_hash:$icons_hash', recovery)
        self.assertIn('-map "$work/icons.erofs" /LiveOS/icons.erofs', finalizer)
        self.assertIn("plymouth.enable=0 rd.debug", finalizer)
        self.assertIn("rd.systemd.show_status=false",
                      (REPO / "scripts/finalize-infinity-disk").read_text())

    def test_welcome_art_is_separate_from_installer_launcher(self):
        setup = (REPO / "config.sh").read_text()
        self.assertIn("iconName: 'infinityos-welcome'", setup)
        self.assertIn("Icon=infinity-installer", setup)
        verifier = (REPO / "scripts/verify-infinity-iso").read_text()
        self.assertIn("iconName: 'infinityos-welcome'", verifier)
        welcome_icon = REPO / "root/usr/share/icons/hicolor/256x256/apps/infinityos-welcome.png"
        self.assertEqual(welcome_icon.read_bytes(), (
            REPO / "root/usr/share/cockpit/anaconda-webui/infinityos-installer-mascot.png"
        ).read_bytes())
        self.assertNotEqual(welcome_icon.read_bytes(), (
            REPO / "root/usr/share/icons/hicolor/256x256/apps/infinity-installer.png"
        ).read_bytes())
        generator = (REPO / "scripts/generate-mascot-assets.py").read_text()
        self.assertNotIn('f"{size}x{size}/apps/infinity-installer.png"', generator)
        self.assertNotIn("refind-theme", generator)
        refind_generator = (REPO / "scripts/generate-refind-icons.sh").read_text()
        generated_names = refind_generator.split("for name in ", 1)[1].split("; do", 1)[0].split()
        for name in ("infinityos", "infinityos-live"):
            self.assertTrue((REPO / f"assets/refind-icons/{name}.svg").is_file())
            self.assertIn(name, generated_names)

    def test_live_session_settings_reach_account_created_on_first_boot(self):
        setup = (REPO / "config.sh").read_text()
        self.assertIn("/etc/skel/.config/autostart/infinityos-live-power.desktop", setup)
        self.assertNotIn("/home/liveuser/.config/autostart/infinityos-live-power.desktop", setup)
        self.assertIn("system-db:infinityos-live", setup)
        self.assertIn("idle-delay=uint32 0", setup)
        self.assertIn("idle-activation-enabled=false", setup)
        self.assertIn("sleep-inactive-ac-type='nothing'", setup)
        self.assertIn("sleep-inactive-battery-type='nothing'", setup)
        self.assertNotIn("disabled-extensions=['ghostty@infinityos.org']", setup)
        target_setup = (REPO / "root/usr/libexec/infinityos-liveinstall-boot-setup").read_text()
        self.assertIn("printf 'user-db:user\\nsystem-db:local\\n' > /etc/dconf/profile/user", target_setup)
        self.assertIn("rm -f /etc/dconf/db/infinityos-live", target_setup)
        self.assertIn("rm -f /etc/skel/.config/autostart/infinityos-live-power.desktop", target_setup)

    def test_live_session_skips_both_background_update_entry_points(self):
        units = REPO / 'packages/infinity-updater/root/usr/lib/systemd/user'
        for suffix in ('timer', 'service'):
            with self.subTest(suffix=suffix):
                unit = (units / f'infinity-updater.{suffix}').read_text()
                section = unit.split('[Unit]\n', 1)[1].split('\n[', 1)[0].splitlines()
                self.assertIn('ConditionKernelCommandLine=!rd.live.image', section)
                self.assertIn('ConditionPathExists=!/run/initramfs/live', section)

    def test_new_accounts_start_with_ephemeral_gpaste_history(self):
        setup = (REPO / "config.sh").read_text()
        defaults = (REPO / "root/usr/share/infinityos/gpaste-new-user.d/00-storage").read_text()
        self.assertIn("dconf compile /etc/skel/.config/dconf/user /usr/share/infinityos/gpaste-new-user.d", setup)
        self.assertIn("storage-backend='none'", defaults)
        self.assertIn("storage-backend-revision=uint64 3", defaults)
        self.assertIn("etc/skel/.config/dconf/user", (REPO / "scripts/verify-infinity-iso").read_text())

    def test_release_has_an_installed_system_audit(self):
        audit = (REPO / "root/usr/libexec/infinityos-audit-install").read_text()
        image_check = (REPO / "scripts/verify-infinity-iso").read_text()
        self.assertIn("active_infinity_boot", audit)
        self.assertIn("EFI/refind/refind_", audit)
        self.assertIn("/etc/infinityos/refind-installed", audit)
        self.assertIn("/var/lib/infinityos/backups-ready", audit)
        self.assertIn("infinityos-audit-install", image_check)
        builder = (REPO / "kiwi-build").read_text()
        finalizer = (REPO / "scripts/finalize-infinity-iso").read_text()
        self.assertIn("scripts/finalize-infinity-iso", builder)
        self.assertIn('install -m 0644 "$kernel" "$efi_mount/os/linux"', finalizer)
        self.assertIn("menuentry \"Launch system\"", finalizer)
        for label in ("live", "check", "safe"):
            self.assertIn(f"icon /EFI/BOOT/infinity-theme/icons/os_infinityos_{label}.png", finalizer)
        self.assertIn("-find / -wholename /boot/grub2 -exec rm_r --", finalizer)
        self.assertIn('-find / -wholename "/boot/$arch/loader/grub2" -exec rm_r --', finalizer)


if __name__ == "__main__":
    unittest.main()
