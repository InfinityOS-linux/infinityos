# GPU settings and GameHub monitoring

Open **InfinityConfig → Tools → Overclocking** or run `infinity-config --tab Overclocking`. Select a GPU if several are present. The readings are live while the page is open. An em dash means a sensor is unavailable. Each row shows the active setting and the range supplied by the device.

**InfinityUpdater → System packages** installs LACT with the InfinityConfig update. Restart after updating to start the service and load the GameHub changes. The Fedora 45 x86_64 and aarch64 images include the same packages. No overclock, voltage change or AMD kernel option is enabled by the update.

## What you can change

- **AMD.** Supported RDNA devices offer a voltage offset, a GPU clock limit or offset, and a memory clock limit when LACT reports those ranges. The negative voltage offset lowers the requested voltage. If Overdrive is disabled, open LACT and review its [setup instructions](https://github.com/ilya-zlobintsev/LACT/blob/v0.10.2/docs/Overclocking-%28AMD%29.md) before enabling it. This can rebuild the initramfs and requires a restart.
- **NVIDIA.** Supported drivers offer GPU and memory offsets for the P0 performance state. For undervolting, choose an exposed voltage point and set its frequency. Flatten caps higher voltage points at that frequency within their allowed bounds. Each point keeps its original voltage and index. Review every changed point. Reset an existing global GPU offset before editing the curve. Use the per-point reset to remove overrides. NVIDIA curve editing depends on driver support for NVAPI and P0 limits.
- **Power limits** appear separately where the card reports usable limits. Intel support is limited to monitoring and supported power caps. Some integrated GPUs and virtual machines only support monitoring. If LACT cannot find a GPU, check the installed driver and use Refresh.

## Testing and recovery

Save work first. Close other GPU tuning tools and disable automatic LACT profile switching before editing. The daemon has one pending confirmation shared across clients. Changing profiles or applying settings concurrently can invalidate a trial.

Review changes compares the draft with the active profile. Try settings applies the changes temporarily. Keep settings confirms them after a readback check. Revert now requests an immediate rollback. If the countdown expires, LACT attempts to restore the previous settings automatically. A trial cannot guarantee stability or recovery from a crash. Check LACT if the result is uncertain. If saved settings prevent login, consult [LACT recovery](https://github.com/ilya-zlobintsev/LACT/blob/v0.10.2/docs/Recovering-from-a-bad-overclock.md) before using its temporary boot reset.

If the service is offline, check `systemctl status lactd.service`. An administrator can start it with `sudo systemctl enable --now lactd.service`. Access follows LACT's local socket permissions. InfinityConfig does not change group membership.

## Pinning GameHub

Press **Ctrl+Shift+G** and drag the title bar where you want it. **Pin** keeps the full live panel over the game without the dark background and returns input to the game. Press **Ctrl+Shift+G** to dismiss the floating panel. **Pin Minibar** uses the compact HUD configured under Options → Customize. Reopen GameHub to unpin it.

## Packaging and verification

The client targets the [LACT 0.10.2 socket API](https://github.com/ilya-zlobintsev/LACT/blob/v0.10.2/docs/API.md). Other versions remain read-only. The build stages the MIT-licensed LACT binaries from [Fedora Copr build 11575710](https://copr.fedorainfracloud.org/coprs/ilyaz/LACT/build/11575710/), checks pinned hashes and signs the packages in the stable Infinity OS repository. The system does not need a third-party repository enabled. For upgrades, review the protocol and driver mappings before updating the two checksums and version gates.

Run `python3 tests/test_config_overclocking.py`, the GTK page tests with a display, and the GNOME Shell smoke test. Verify driver-specific readback, rollback after timeout, per-device isolation and persistence after reboot on physical hardware before treating a new driver as validated.
