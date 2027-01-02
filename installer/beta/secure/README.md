# InfinityOS 2.1 Chroma Secure Boot VM pilot

This is a local x86_64 QEMU/KVM build. It uses the Chroma installer from VM Beta 5 with a separate signed boot path. The stable release, Anaconda and the public beta channel are unchanged.

## Try it

On an x64 InfinityOS or Fedora host, keep the ISO, checksum file and `run-secure-vm` together. The launcher needs QEMU, KVM, Fedora's edk2-ovmf Secure Boot firmware and 8 GiB of available RAM. Leave room for a 48 GiB sparse disk to grow. Use only disposable guest storage.

```bash
bash run-secure-vm install
```

The launcher checks the ISO against its checksum file, copies the stock pre-enrolled OVMF variables into a new guest directory and starts the VM. Wait for the default selection to start InfinityOS. Complete the wizard and select **Restart** to boot the installed disk. To start the VM again later, run the following command.

```bash
bash run-secure-vm boot
```

To name another VM, use the same second argument for both commands, for example `install trial2` and `boot trial2`. This pilot has a separate launcher and does not attach a host controller, physical disks or USB devices. The checksum detects corruption. Obtain it from an independently trusted source before using an externally distributed copy.

## What changes

The firmware starts the Fedora shim. Its embedded vendor trust allows the signed Fedora GRUB loader and the Fedora kernel already in the InfinityOS image to run. The signed VM path uses GRUB for both live and installed boots. It reuses the InfinityOS menu metadata so that kernel changes, TV mode, recovery, backups and the default Btrfs root stay synchronized. It does not activate the unsigned rEFInd executable. The regular VM beta retains rEFInd.

The installer requires a guest reporting Secure Boot enabled and Linux lockdown in integrity or confidentiality mode. It checks the three bundled EFI files before installation. It writes the shim, GRUB, MokManager and menu to the new EFI partition. The named entry points to `EFI/fedora/shimx64.efi`. The removable-media fallback points to the same shim bytes under `EFI/BOOT/BOOTX64.EFI`. No new trust anchor, MOK, firmware change on the host or private key is required.

This relies on the firmware already trusting the signing chain and allowing the relevant third-party CA. Revocation lists or firmware policy can reject an otherwise signed image. Do not treat a Secure Boot failure as permission to disable validation. Inspect firmware policy, package versions and current vendor advisories.

## Build from the reviewed local VM beta

Use x86_64 Fedora 45 or InfinityOS with the Fedora 45 RPM public key already trusted. Required tools include Bash, Python 3, curl, rpmkeys, rpm2cpio, cpio, xorriso, isomd5sum, dosfstools, mtools, util-linux and grub2-script-check. The output directory must already exist. Run from the OS repository.

```bash
mkdir -p ../VM-Secure-Boot
installer/beta/secure/build-secure ../VM-Beta-5/InfinityOS-2.1-Chroma-Installer-VM-Beta-x86_64.iso ../VM-Secure-Boot
python3 -m unittest discover -s installer/beta -p 'test_secure_boot.py'
```

The remaster pins the reviewed input ISO, kernel, Fedora RPMs and extracted EFI files. To use cached RPMs, set `FEDORA_RPM_DIR` to their absolute directory. Both the RPM signatures and SHA-256 values must pass. Revising a pin requires reviewing the new packages, testing both paths and regenerating the output checksum.

## Before production

- Re-test with current firmware, Secure Boot revocations and real devices. Physical disk installation remains blocked by the beta service. The pilot does not test NVIDIA, third-party kernel modules or a full snapshot restore.
- Provide updates for the pinned EFI files on both boot paths. These pilot copies do not track Fedora RPM updates automatically. Test booting an updated kernel, rollback and revocation handling before general release.
- The kernel is signed. The separate initramfs, GRUB configuration, installer overlay and root filesystem are outside that signature. Use an authenticated release channel. Evaluate signed unified kernel images if the product needs a signed initramfs and embedded command line.
- Keep the stock signed components intact. A custom kernel, unsigned rEFInd or locally built modules need their own trust path. A distribution-specific shim requires review, signing infrastructure and a revocation plan. See [shim documentation](https://github.com/rhboot/shim), [shim review](https://github.com/rhboot/shim-review/blob/main/README.md) and [Microsoft UEFI submission requirements](https://learn.microsoft.com/en-us/windows-hardware/drivers/dashboard/file-signing-reqs).
