# Fresh-install smoke test

For the short source, ISO and desktop checks first, use
[Infinity OS versus Fedora regression gates](infinityos-delta-tests.md).

Test each final Chroma ISO on a new UEFI VM with writable firmware variables.
Use a disposable 48 GiB NVMe disk with a unique serial and 512-byte logical
sectors. Attach the ISO as read-only media. Do not pass through host disks.

1. Record the ISO path, SHA-256 and source revision. Verify the SHA-256 against
   the release checksum. The build runs `scripts/verify-infinity-iso` on the
   intermediate KIWI image before adding the Chroma overlay.
2. With Secure Boot off, choose **Check media** from rEFInd. Confirm that Chroma
   opens automatically and **Install OS** reopens it after closing. Check that
   the ISO never appears as a target. Confirm the disk identity before formatting.
3. Choose a language, layout, avatar and account. Complete the installation.
   Save `/run/infinityos-chroma/install.log` and `journalctl -u chroma-beta`
   before shutting down. Detach the ISO.
4. Start from the installed disk and check **Launch system** and **Backups**.
   Sign in with the new account and check the avatar, locale and first-run wizard.
   Confirm that the live installer service and shortcut are absent.
5. Run `sudo /usr/libexec/infinityos-audit-install`. Save the output and check
   the exit status. Reboot and repeat the audit.

Record ARM64 and x64 results independently. On ARM64 check that the installed
`EFI/BOOT/BOOTAA64.EFI` matches `EFI/refind/refind_aa64.efi`. Repeat with a
serial-numbered VirtIO block target. On x64 also test signed GRUB with Secure
Boot enabled. For both, repeat on fresh disks with LUKS2 and with existing GPT
data in a partition outside the chosen free region. Verify that encrypted
volumes unlock and that the preserved files still match their original checksums.

## 2026-10-20 ARM result

- Image: `InfinityOS-44-aarch64-3a68997.iso`, source revision `3a68997`,
  SHA-256 `1121c4cd54be1da419a3cdaec4fa83832775f695fe7803f14c7d47c6965a3633`.
- Test machine: a new Parallels ARM64 UEFI VM, 6 vCPUs, 8 GiB RAM, blank 40 GiB
  virtual disk, Secure Boot off. The installer completed on that disk. The
  installed system booted from the disk twice with the ISO disconnected.
- After the second boot, the current audit returned **14 PASS, 0 FAIL**. The
  image predates the audit change below, so the revised script was copied to
  `/tmp/infinityos-audit-install` and run with `sudo bash` in the installed VM.
  This checks the installed state but does not prove that the revised audit is
  already included in that ISO.
- `bootctl status` reported `systemd-boot 259.9-1.fc44` loaded from
  `/EFI/BOOT/BOOTAA64.EFI` and current entry
  `infinityos-7.2.11-200.fc44.aarch64.conf`. Parallels retained only its
  generic hard-disk NVRAM boot option after reboot. The audit therefore checks
  the active loader and selected entry from `bootctl`, rather than requiring a
  named `BootCurrent` option from `efibootmgr`.
- The wallpaper, dock, first-run application chooser, Infinity Config and Updater were
  visible. The bundled Terminal extension hid a later `gtk-launch` window.
  After copying the revised `extension.js` into the installed VM and restarting
  its graphical session, the initial terminal stayed hidden and a later
  `gtk-launch com.infinityos.GhosTTY` opened a visible window. The revised
  extension is a source fix tested in this VM; it is not present in the tested
  ISO.

**x86_64:** no fresh installation was run. Source and image checks do not
substitute for an installed x86_64 boot, NVIDIA or firmware test.

The [GitHub RPM publication run](https://github.com/InfinityOS-linux/infinityos/actions/runs/39394060346)
for source commit `f7d6f61` completed successfully, including both Terminal
architectures, package signing and Pages deployment. This published the source
fixes as RPMs; it did not rebuild the tested ISO.
