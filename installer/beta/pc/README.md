# InfinityOS 2.1 Chroma installer for x64 and ARM64

This image can erase a real internal drive. Use a spare PC and a drive you can afford to lose. Keep an independent backup and disconnect other drives before testing. Keep recovery keys for any other installed operating system. Never run two installers at the same time.

## Test on a UEFI machine

1. Use the matching ISO and writable EFI variables. On ARM64, disable Secure Boot. Both the ISO and the installed system use native ARM64 rEFInd. On x64, the USB starts through Fedora shim and GRUB. With Secure Boot off, GRUB opens the ISO’s rEFInd menu and the installed system uses rEFInd directly. With Secure Boot on, both menus use signed Fedora GRUB. Keep the same firmware setting after installation. No keys are enrolled.
2. Check the ISO against its SHA-256 file. Write the raw image to a USB stick of at least 8 GB. This replaces everything on that USB stick. Boot in UEFI mode and choose **Check media** or **Check media and start InfinityOS**. Use **Safe graphics** if needed.
3. Check display, keyboard, touchpad, wireless and power in the live session first. Open **Install OS** on the desktop if the wizard is closed. Quit before confirming installation to leave the target unchanged.
4. Choose the internal disk by model, device path, serial suffix and capacity. Confirm the same identity on the final review. **Format drive** deletes all partitions on that disk. Automatic and Custom allocate new partitions in one unused region without shrinking existing filesystems. To enable LUKS2, check **Encrypt InfinityOS and my files**, then enter and confirm your disk passphrase. Back up your files and save your recovery keys before changing partitions.
5. Choose one of eight Chroma pictures and set up your administrator account. The selected picture appears on the login screen. All eight are copied into the installed system’s profile picture directory.
6. Keep AC power and the USB connected until completion. Select **Restart**. Remove the USB when the startup logo reappears. Boot **Infinity OS rEFInd** (Secure Boot off) or **InfinityOS Chroma** (Secure Boot on) and sign in. Step 2 of desktop setup offers Wi-Fi. Connect or choose **Skip for now** to continue offline. Check startup again after a reboot, then verify suspend, updates, audio, graphics and networking. Test recovery on disposable hardware before relying on it.

On x64, Chroma checks internal GPT EFI partitions for Windows Boot Manager and known Linux EFI loaders. With Secure Boot off, rEFInd targets each loader by partition GUID. The signed GRUB menu uses the FAT filesystem UUID. Chroma installs its own EFI partition and changes the firmware boot order. It does not repair missing EFI files or create free space inside an existing partition.

For an existing x64 installation, run **InfinityUpdater**, then open **InfinityConfig → Tweaks → Boot menu → Scan and add**. Approve the scan and restart. This action only updates InfinityOS menus. It leaves the other partitions and firmware boot order alone. A scan with no matches leaves the menu unchanged. Always keep a separate backup and your Windows recovery key.

The installer needs an idle SATA or NVMe drive with a stable identifier and 512-byte logical sectors, including 512e. ARM64 also accepts VirtIO block disks with a serial or WWN. Use a blank disk or a standard GPT with matching primary and backup copies, 128 slots and no active volumes. Allow at least 40 GiB of contiguous unallocated space for Automatic or Custom. A separate home partition needs at least 4 GiB more. Legacy BIOS, native 4K sectors, external targets, storage pools and RAID are outside this installer. If a disk is missing, unmount volumes and restart the live session. Never repair the USB image's partition table to make it an installation target.

The installer adds a new EFI system partition, a separate boot partition and a Btrfs system. It registers a new firmware entry and may change boot order. Existing firmware entries are left in place. If installation fails, record the error and inspect `/run/infinityos-chroma/install.log` and `journalctl -u chroma-beta` before restarting. A failed operation can leave a partially modified target. Review logs for personal information before sharing.

## Optional disk encryption

Encryption starts off. It applies to the new InfinityOS system, including your files and any separate home partition you create in Custom. The EFI and boot partitions remain readable without a key. Existing partitions kept in Automatic or Custom are outside this protection. Formatting the drive still erases all its partitions.

Use a strong disk passphrase of 8–128 printable ASCII characters. Startup uses the US keyboard layout. Keep a safe copy away from the computer. After reboot, enter this passphrase before signing in with your account password. If prompted separately for Home, enter the same disk passphrase again. Chroma does not create a recovery key.

Chroma uses [cryptsetup](https://man7.org/linux/man-pages/man8/cryptsetup-luksFormat.8.html) to format each new encrypted volume and [systemd-cryptsetup-generator](https://www.freedesktop.org/software/systemd/man/latest/systemd-cryptsetup-generator.html) for early boot. The boot configuration identifies volumes by UUID.

## Official release

Use **Build verified InfinityOS ISOs** on main or include `[build iso]` in a main push. Both jobs run `pc/from-release` on a fresh KIWI image of the same revision. They share the Chroma service, wizard and deployment script. Each uses its native rEFInd loader, theme and controller driver from the verified base. Only x64 adds the signed shim and GRUB payload. Chroma verifies and mounts the pristine live EROFS filesystem read-only before partitioning. The running session and installer overlay are excluded from the copy.

The publisher verifies both images and publishes the pair and their SHA-256 and MD5 files to the official R2 release path. The website reads the stable manifest. No beta workflow or separate beta download is needed.

## Local smoke test

Run `installer/beta/pc/build-pc PINNED_6d24530_X64_ISO EMPTY_OUTPUT_DIRECTORY` to test the UI with pinned local payloads. These local remasters are not release artifacts.

## Validation scope

The ARM64 boot test used QEMU with AAVMF, a read-only VirtIO test ISO, the ARM64 release kernel and a diagnostic initramfs. It reached Linux through `BOOTAA64.EFI` and found the Chroma overlay. A complete ARM64 installation and reboot remain to be tested. On QEMU/KVM firmware that omits the Secure Boot variable entirely, Chroma requires the kernel to report lockdown off. Physical machines must report Secure Boot off.

The x64 tests used QEMU with OVMF and disposable 48 GiB SATA and NVMe drives. No host storage was passed through. With Secure Boot off, the wizard formatted SATA, preserved the NVMe partition and test data, and booted the installed OS via rEFInd. The new password opened desktop setup. With Secure Boot enabled, Automatic installed into free space on NVMe, retained the existing test data and reached login with the ISO removed. The custom NVMe test preserved an existing partition, created a separate home and reached Polish graphical login through signed GRUB. The custom test used an instrumented copy with a temporary service to drive the installer backend. A firmware variant without a readable Secure Boot variable was blocked in earlier testing.

QEMU’s virtual USB 3.0 controller showed intermittent boot failures, including an unsupported image message before GRUB and a loader error in rEFInd. The same image reached the wizard via virtual USB 2.0 and VirtIO. Use a read-only VirtIO device for the ISO in QEMU. The USB 3.0 failure is unresolved. Physical firmware, real storage controllers, proprietary drivers and power management remain unverified.
