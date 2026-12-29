# InfinityOS 2.1 Chroma PC beta

This image can erase a real internal drive. Use a spare PC and a drive you can afford to lose. Keep an independent backup and disconnect other drives before testing. Keep recovery keys for any other installed operating system. Never run two installers at the same time.

## Test on a PC

1. Use an x86_64 UEFI machine with readable Secure Boot status and writable EFI variables. The signed Fedora shim and GRUB are used with Secure Boot on or off. The firmware must trust the loader when verification is enabled. No keys are enrolled. No automatic third-party module signing is provided.
2. Check the ISO against its SHA-256 file. Write the raw image to a USB stick of at least 16 GB. This replaces everything on that USB stick. Boot in UEFI mode and choose **Check media and start InfinityOS**. Use **Safe graphics** if needed.
3. Check display, keyboard, touchpad, wireless and power in the live session first. Open **Install OS** on the desktop if the wizard is closed. Quit before confirming installation to leave the target unchanged.
4. Choose the internal disk by model, device path, serial suffix and capacity. Confirm the same identity on the final review. **Format drive** deletes all partitions on that disk. Automatic and Custom allocate new partitions in one unused region without shrinking existing filesystems. Disk encryption and automatic dual boot setup are unavailable.
5. Keep AC power and the USB connected until completion. Shut down, remove the USB, boot **InfinityOS Chroma** and sign in. Check startup again after a reboot, then verify suspend, updates, audio, graphics and networking. Test recovery on disposable hardware before relying on it.

The installer needs an idle SATA or NVMe drive with a stable identifier and 512-byte logical sectors, including 512e. Use a blank disk or a standard GPT with matching primary and backup copies, 128 slots and no active volumes. Allow at least 40 GiB of contiguous unallocated space for Automatic or Custom. A separate home partition needs at least 4 GiB more. Legacy BIOS, native 4K sectors, external targets, storage pools and RAID are outside this beta. If a disk is missing, unmount volumes and restart the live session. Never repair the USB image's partition table to make it an installation target.

The installer adds a new EFI system partition, a separate boot partition and a Btrfs system. It registers a new firmware entry and may change boot order. Existing firmware entries are left in place. If installation fails, record the error and inspect `/run/chroma-beta/install.log` and `journalctl -u chroma-beta` before restarting. A failed operation can leave a partially modified target. Review logs for personal information before sharing.

## GitHub Actions

Push to the dedicated `beta` branch to run **Build InfinityOS PC beta**. Include `[build only]` in the head commit message to verify and archive an image without publishing it. The workflow runs on pushes, independently of the manual stable workflow on `main`.

The job verifies the current official x64 image from the stable manifest and uses its EROFS payload, signed kernel and initramfs. It builds the wizard and boot setup from the beta branch, assembles the signed USB boot path from Fedora packages, and checks the final archive, EFI partition, both checksums and installation media. Changes to base OS packages reach beta via the next official x64 image. GitHub keeps the build artifact for seven days.

Only the publish job receives the existing repository R2 credentials. It rejects stale reruns before uploading, uses immutable SHA-256 directories, verifies files, then writes `beta/installer/pc/latest.json` last. The stable manifest and previous releases are untouched. A new push is sufficient to rebuild against a newer official base.

## Local remaster and staging

From the OS repository, with the signed globe VM image, xorriso, mtools, util-linux, GRUB tools and isomd5sum available, use an empty output directory.

```bash
mkdir ../PC-Beta
installer/beta/pc/build-pc ../VM-Globe-Poland-Smooth/*.iso ../PC-Beta
cd ../PC-Beta
sha256sum --check *.iso.sha256
```

The builder checks the pinned base, adds a PC-only marker, updates both GRUB configurations and the appended EFI partition, compares the packaged installer files and checks the signed payload hashes. It preserves the original live filesystem and installation archive. The legacy VM media have no PC marker and stay restricted to the tagged virtual disk.

From the OS repository, stage the immutable ISO and checksum metadata locally.

```bash
export R2_PUBLIC_URL=https://pub-e469fa86a4a44e72bc57e09b9a85eb81.r2.dev
python3 installer/beta/publish.py ../PC-Beta/*.iso ../PC-Beta/www/download/beta
```

The PC channel uses `beta/installer/pc/` only. For a release, configure bucket-scoped R2 credentials locally, set `R2_ACCOUNT_ID` and `R2_BUCKET`, install boto3 and append `--upload-beta` to the staging command. The publisher checks object sizes and uploads the manifest last. The website reads the PC manifest dynamically and checks the release URL, image length and SHA-256 and MD5 files before showing the download. No website rebuild is required. Run the website tests with `BETA_DIR` pointing to the release directory. Verify the public ISO digest after uploading.

## Validation scope

QEMU with OVMF, a USB mass-storage image, two disposable 48 GiB disks and no host passthrough was used for installer testing. Automatic on NVMe with Secure Boot enabled preserved a test partition. Confirmed whole-disk replacement on SATA with Secure Boot disabled left the NVMe partition table intact. Both installed systems reached graphical login without installation media. A firmware variant without a readable Secure Boot variable was blocked. One USB boot returned an unsupported image error before GRUB during testing. The same firmware booted on retry, including with the finished ISO. Physical firmware, real storage controllers, proprietary drivers and power management remain unverified.
