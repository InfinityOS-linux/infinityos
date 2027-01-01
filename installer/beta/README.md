# InfinityOS Chroma VM beta

The [official x64 and ARM64 installer](pc/README.md) is built by the main release workflow. The instructions below cover the older VM-only development harness.

This experiment remasters a verified InfinityOS 2.1 live ISO. No stable build job, KIWI input, stable release object or existing Anaconda hook changes. The default live welcome on **this beta ISO only** opens the GTK wizard. With Secure Boot off, close the wizard and open the grayscale **Legacy Installer** shortcut below **Install OS** to use Anaconda. Do not run both installers together.

## Installation messages

The first six messages rotate every 16 seconds as the disk is prepared and files are copied. The dots show which message is visible. The phase below them comes from the installer service. When system configuration starts, the wizard switches to the last message and holds it through account creation and verification. Completion and failures interrupt the slideshow immediately. A fast install can skip messages. The slideshow never delays installation.

English and Polish copy and the seven line illustrations live in `slides.py`. With desktop animations disabled the text changes without motion and the phase label replaces the pulsing bar.

## Try it on an x86_64 InfinityOS host

Put `run-vm` next to `InfinityOS-2.1-Chroma-Installer-VM-Beta-x86_64.iso` and its SHA-256 file. Use a host with KVM, QEMU, edk2-ovmf and at least 8 GiB of RAM available for the VM. Leave room for the guest disk to grow. The default guest has 6 vCPUs, 8 GiB RAM and a 48 GiB sparse disk.

```bash
sha256sum --check InfinityOS-2.1-Chroma-Installer-VM-Beta-x86_64.iso.sha256
bash run-vm install
```

Choose **Launch system** at the rEFInd menu. The wizard opens after GNOME starts. Choose a language and click Next to check the destination. Choose a disk layout and optionally enable [disk encryption](pc/README.md#optional-disk-encryption). Then select a profile picture, then enter a username and confirm the password. Review your choices before installing. Shut down from the final screen. Once QEMU exits, start the installed disk without the ISO.

```bash
bash run-vm boot
```

The launcher creates `chroma-vm/` beside itself. It refuses to overwrite an existing machine. For another test, use `bash run-vm install trial2` and later `bash run-vm boot trial2`. Never point this beta at real storage, USB media or a virtual disk containing valuable data.

## Language globe

The language page starts over Poland with a white and red country badge and
“Cześć”. The globe turns to the selected region and the greeting travels with
its marker. Back and Next replay the introduction. Changing the language during
the flight redirects the globe from its current position.
The marker illustrates a language choice and does not request location access.
GTK uses Pycairo and the PyGObject Cairo bridge for the animation. Explicitly
disabling desktop animations immediately shows the destination. Images without
the bridge use the static illustration.

The dotted land mesh is sampled from [Natural Earth 1:110m Land](https://www.naturalearthdata.com/downloads/110m-physical-vectors/110m-land/).
The Poland badge uses [Natural Earth 1:50m country boundaries](https://www.naturalearthdata.com/downloads/50m-cultural-vectors/50m-admin-0-countries-2/).
To rebuild both, follow the instructions in `make_land.py`. The ISO contains the
prepared mesh and does not need the generator.

## Try the partition editor

To try all three modes, run `bash run-vm layout partition-test`. This creates a fresh 128 GiB sparse VM disk with two disposable ext4 partitions called Archive and Photos. The launcher needs sfdisk and mkfs.ext4. The partitions each hold a sample Keep.txt file. They leave two separate gaps of about 45 GiB and 61 GiB. Never use a disk with valuable files. After installing and shutting down, run `bash run-vm boot partition-test`.

- **Format drive and install only InfinityOS** replaces the partition table, deleting all existing partitions, files and operating systems on the virtual disk. It requires a separate checkbox and **Erase and install** on the review screen. This is not a secure data wipe.
- **Automatic** is selected when available and picks the largest single unallocated region. It creates a 1 GiB EFI partition, a 2 GiB boot partition, and a Btrfs filesystem with separate root and home subvolumes that share space.
- **Custom layout** lets you select a free region and choose how much of it to use. Leave the slider at the end to use all of the selected region. You can also create a separate Btrfs home partition of at least 4 GiB. The color bar updates while you edit. Hover over it for a list of existing and planned partitions in disk order.
- **Review** shows the target, offset, and partition sizes. Nothing is written until you confirm installation. The VM service recomputes the layout and checks the disk sequence, table and installation archive before writing. For Automatic and Custom it verifies all old entries. For all three options it checks each newly assigned partition GUID and range before formatting.

Unallocated space is outside partitions. Space available inside a filesystem is never counted. A failed operation may leave new partitions on the disk. There is no automatic rollback. This release adds its own EFI partition and changes VM firmware boot order. For dual-boot discovery and repair on x64, see [PC installation](pc/README.md).

## Live session and gamepads

Close the wizard with × and reopen it from **Install OS** on the live desktop. The language sets keyboard and time zone defaults. Use **Change settings** to override them or **Use my location** to request a one-time suggestion.

The regular launcher leaves input devices alone. To give a dedicated controller to a separate guest, save both launchers together. Run `bash run-vm-controller` to list joystick devices, then use `bash run-vm-controller /dev/input/eventN` with the correct number. Check the device name again after reconnecting it. QEMU takes exclusive use until it exits. No root privileges are needed. After shutdown, use `bash run-vm boot chroma-pad` or `bash run-vm-controller /dev/input/eventN boot` with the gamepad.

The live wizard uses the GameHub SDL3 reader while focused. Use the D-pad or left stick to move, A (south) to select, B (east) to go back. On a field, A starts editing, directions change the value, A accepts and B cancels. Shoulder buttons jump ten time zones. On account fields, A opens the on-screen keyboard. Use A to type, the left shoulder button to delete and B to close. Review starts on Back. Move to the confirmation checkbox when formatting, then to the install button and press A. Controller input is scoped to the wizard and does not control firmware menus or the GNOME desktop.

## Scope

- x86_64 QEMU/KVM, UEFI, Secure Boot off, one blank or standard GPT VirtIO disk named vda, serial CHROMA-BETA, minimum 40 GiB. The launcher assigns the serial. No storage passthrough. Standard GNOME Boxes defaults alone will not meet the disk checks.
- Automatic and Custom require at least 40 GiB of contiguous free space. All modes require 512-byte logical sectors and a standard 128-entry GPT on partitioned disks. No shrinking, individual partition deletion, physical GPU driver provisioning or ARM support. A disk without recognized signatures can still contain files. Always use a new disposable guest.
- English and Polish UI. The system preferences include 15 language choices. Automatic suggestions require permission and a working GNOME location service. Nearest-city guesses may be wrong. Offline or unsupported regions can be configured manually. The first user is a local administrator (wheel). Choose one of eight pictures, a username starting with a lowercase ASCII letter (up to 31 lowercase letters, digits, hyphens or underscores), and a password of 8–128 printable characters. After reboot, sign in with that password.
- This is a separate build artifact. The release ISO remains the source of the live desktop. The install archive is built from its pristine read-only EROFS tree, independently of live-session changes. This adds approximately 4.18 GB. It avoids rsync during deployment. A damaged source ISO can still prevent a build. SHA-256 verification here detects damaged bytes and does not authenticate a maliciously replaced ISO.

## Build locally

Run from the repository root on x86_64 Fedora or InfinityOS with Bash, Python 3, KVM, QEMU, cpio, coreutils, xorriso, isomd5sum, zstd and 35 GiB or more of spare scratch capacity. No host root privileges are required. Obtain the checksum independently from the release page. Only use trusted InfinityOS images. The build runs the source kernel in an isolated guest.

```bash
mkdir -p outdir
installer/beta/build-iso /path/to/verified-stable.iso "$STABLE_SHA256" "$PWD/outdir/InfinityOS-2.1-Chroma-Installer-VM-Beta-x86_64.iso"
cp installer/beta/run-vm* outdir/
python3 -m unittest discover -s installer/beta -v
# On a test GTK display, include the wizard tests
CHROMA_TEST_DISPLAY=1 python3 -m unittest discover -s installer/beta -v
```

The build guest reads EROFS and creates a zstd archive preserving owners, hard links, extended attributes and ACLs. The new ISO uses dracut live updates for the wizard and service. The archive excludes that overlay. The service validates the archive, VM and destination, then rechecks the reviewed disk sequence and mount identity before commit. The user interface talks to the service on a guest-local Unix socket restricted to liveuser. A job survives UI closure. The service uses a private mount namespace, rebuilds initramfs, applies InfinityOS boot setup and restores SELinux labels.

Use `journalctl -b -u chroma-beta` and `/run/infinityos-chroma/install.log` in the live VM for troubleshooting. A failed deployment can leave a partial guest disk. Save logs before shutdown and create a fresh VM for the next run. Do not retry on a partially installed disk.

## Prepare a separate website and R2 release

The current public release publisher accepts a pair of architectures and deletes older releases. Keep it out of this flow. From the repository root, render the proposed website route locally with the existing public R2 origin in `R2_PUBLIC_URL`.

```bash
python3 installer/beta/publish.py outdir/InfinityOS-2.1-Chroma-Installer-VM-Beta-x86_64.iso outdir/www/download/beta
```

Default mode only validates the local checksum, writes the page and manifest, and prints the planned keys. For a separately approved release, the optional `--upload-beta` flag uses boto3 with the existing R2_ACCOUNT_ID, R2_BUCKET and scoped AWS environment credentials. Uploads stay below `beta/installer/<iso-sha256>/`. The last upload is `beta/installer/latest.json`. There is no cleanup or modification of `releases/` or the stable root manifest. This uses the [R2 S3 API](https://developers.cloudflare.com/r2/get-started/s3/).

Before making the page public, verify the uploaded ISO SHA-256 independently and test a fresh guest. Copy the generated page to the website's `/download/beta/` route only after verifying the links. The actual website source is separate from this repository. Leave the regular download button and Anaconda in place.
