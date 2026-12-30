# Overclocking in InfinityConfig

> This document records the original design proposal. For the shipped features, installation and recovery steps, see [GPU settings and GameHub monitoring](infinityconfig-overclocking.md).

**Design proposal for Infinity OS 45.** Add **Tools → Overclocking** beside Proton. Let people see what their GPU supports, adjust one or more values, review the exact changes and try them temporarily before saving. LACT owns hardware access, profiles, persistence and rollback. InfinityConfig stays an unprivileged GTK 4 client.

## What the user sees

1. **Choose a GPU.** The crystal banner shows the model, LACT connection and active profile. Show a picker only for multiple devices. Disambiguate identical models with their PCI locations and bind edits to the daemon's device ID and profile. Never move a draft to another device.
2. **Check readings.** Show available temperature, power draw, GPU clock and fan speed with short trends. Name the temperature sensor when several are available. Mark stale values and leave gaps for unavailable samples. Keep measured clock speed visually separate from its configured limit.
3. **Tune.** Pair each slider with a keyboard-editable number, unit, allowed range and applied value. Start with the actual configuration and no edits. Distinguish automatic values from explicit limits. Show an edited label and change count. Discard clears the draft. A per-field return to driver defaults should stage removal of that override only where the API supports it.
4. **Review changes.** Show device, active profile and just the edited rows with old and new values. Explain that a GPU crash can interrupt work and that a brief trial cannot establish stability. Back preserves the draft. Try settings is the first action that changes hardware.
5. **Keep or revert.** Show a visible countdown with Keep settings and Revert now. Keep requires a deliberate second action. Let the timer expire if the user does nothing. Re-read state after every outcome. Show an uncertain result if the daemon cannot verify it.

The preview uses synthetic readings, ranges and a pre-edited voltage offset to demonstrate review. Ship no suggested offsets, automatic overclock, universal undervolt preset or background tuning on startup. Scope this feature to GPUs.

## Hardware coverage

| What the driver and LACT expose | Initial experience |
| --- | --- |
| AMD with a supported voltage offset | Offer negative offsets through zero for undervolting. Preserve any pre-existing setting outside the editable range until the user explicitly changes it. Offer core and VRAM limits or offsets using the actual reported semantics. |
| AMD with Overdrive off | Explain which controls are locked. Offer setup guidance through LACT and recheck after reboot. Keep available monitoring and permitted controls usable. |
| NVIDIA with writable offsets | Offer supported GPU and memory offsets and power cap. Direct users to LACT for voltage–frequency curve editing initially. Add an integrated curve editor after device-specific validation. |
| Intel or other limited devices | Show supported readings, bounded power caps and any validated in-range clock controls. Do not label a stock-range limit as overclocking. |
| No writable settings | Keep monitoring available with a specific reason. If no GPU is detected, show a distinct empty state and Retry. |

Gate every row independently. Require a known schema, units, valid bounds, step semantics and any driver prerequisites. Preserve missing fields and distinguish zero from unavailable. If a change requires an additional mode switch, show it in review or leave that control locked. Never infer an allowed range from the model name. A power cap is a separate control from undervolting.

These distinctions follow [LACT hardware support](https://github.com/ilya-zlobintsev/LACT/blob/master/docs/Hardware-Support.md), [vendor-specific undervolting](https://github.com/ilya-zlobintsev/LACT#features) and [AMD Overdrive setup](https://github.com/ilya-zlobintsev/LACT/blob/master/docs/Overclocking-%28AMD%29.md).

## Implementation sequence

### 1. Establish the daemon contract and packaging

- Start with [LACT v0.10.2](https://github.com/ilya-zlobintsev/LACT/releases/tag/v0.10.2) as a compatibility target. Capture sanitized fixtures from that release and verify the actual packaged build. Check Fedora 45 availability, architecture support, signatures, service unit, dependency resolution and updates before choosing a distribution source.
- Keep LACT optional initially. Use the existing system install when available. Provide setup instructions and Retry for missing packages or a stopped service. Offer Open LACT only when its launcher exists. Handle denied socket access separately and respect the administrator's socket policy. Avoid automatic repository enrollment, permission changes, service activation, kernel edits or initramfs rebuilds.
- In `packages/infinity-config/infinity-config.spec`, compile and package `config_overclocking*.py`, bytecode and `crystal-overclocking.svg`. Leave `teams/workstation.xml` unchanged for the optional rollout. Check the installed RPM and booted image with and without LACT.

### 2. Land a read-only page

Place the new modules beside `config.py` in `packages/infinity-config/root/usr/share/infinityos/`.

| File | Responsibility |
| --- | --- |
| `config.py` | Register the grouped tab after Proton, the named stack child, banner style and `self.tabs` entry for `infinity-config --tab Overclocking`. Replace the immediate-apply footer while this page is visible. Check pending work before any close handler tears down another page. |
| `config_overclocking_page.py` | Follow `ProtonPage` for lazy loading. Reuse `Surface`, compact navigation, `banner()` and `section()`. Own the device picker, readings, draft, review and countdown. Keep trial actions visible even when the form scrolls. |
| `config_overclocking.py` | Implement a GTK-independent local socket client, version checks, capability mapping, validation, configuration merge and trial state. Make transport and monotonic clock injectable for tests. |
| `config_overclocking_i18n.py` | Cover English and Polish labels, plural forms, accessibility labels, setup guidance and errors. |

Use newline-delimited JSON over `/run/lactd.sock` with bounded reads, deadlines and serialized requests. Query `system_info`, `list_devices`, `list_profiles`, `device_info`, `device_clocks_info`, `device_stats` and `get_gpu_config` as applicable. Read on a worker and dispatch updates through GLib. Discard replies for stale device selections or closed pages. Poll stats about once a second only while visible, with at most one poll in flight. Prioritize trial actions over telemetry. Stop on disconnect, suspend or page exit and refresh on return.

Follow the [versioned API](https://github.com/ilya-zlobintsev/LACT/blob/v0.10.2/docs/API.md) and [request schema](https://github.com/ilya-zlobintsev/LACT/blob/v0.10.2/lact-schema/src/request.rs). Keep writes disabled for untested schema versions. No TCP listener, direct sysfs writes, YAML edits or second privileged service are needed.

### 3. Enable guarded writes

1. Snapshot the active profile, GPU ID, configuration and capability ranges. Handle an absent configuration explicitly using verified defaults for that schema. If defaults cannot be established, stay read-only.
2. Validate every edit locally and again at submission. Re-read the profile, configuration and limits before applying. If anything relevant changed, pause for review. Initially disable writes while automatic profile switching is active. Preserve unrelated settings such as fan curves and power states.
3. Merge only the reviewed fields into the fresh configuration and send one `set_gpu_config`. Never automatically retry a write after a timeout. If LACT reports an existing pending change, leave it alone.
4. Use the duration returned by LACT and a conservative monotonic deadline that accounts for request latency. The [API example](https://github.com/ilya-zlobintsev/LACT/blob/v0.10.2/docs/API.md) uses five seconds. Never hard-code this value in production. Disable further edits and device changes during the trial.
5. Send `confirm_pending_config` with `confirm` or `revert` only for a still-current trial initiated by this client. Block double activation. On navigation or close during a trial, offer to revert and leave or stay. Never auto-confirm. After expiry, connection loss, suspend or ambiguous ownership, send no late confirmation. Reconnect and verify before allowing more edits.
6. Reconcile the profile and configuration with the expected outcome. An accepted command alone cannot prove disk persistence or successful hardware rollback. If the result is uncertain, show the last verified state, provide Retry and link to [LACT recovery guidance](https://github.com/ilya-zlobintsev/LACT/blob/master/docs/Recovering-from-a-bad-overclock.md). Test recovery on Infinity OS boot paths before publishing distribution-specific instructions.

**Concurrency limitation.** The [daemon handler](https://github.com/ilya-zlobintsev/LACT/blob/v0.10.2/lact-daemon/src/server/handler.rs) tracks one pending confirmation. The command carries no per-client transaction ID. Serialize trials across GPUs, recheck the expected profile and config before confirmation and warn against simultaneous editing in LACT. Those checks cannot fully eliminate a race with another writer. If exclusive control is required, gate writes until upstream supports transaction ownership.

### 4. Verify before enabling each hardware path

- **Backend tests** in `tests/test_config_overclocking.py` should exercise a fake Unix socket, malformed and delayed replies, missing fields, signed offsets, range and unit conversion, null configs, preservation of unknown fields, profile conflicts, daemon restarts, competing clients and every trial outcome. Assert zero writes on discovery, typing, review, discard or expiry.
- **GTK tests** in `tests/test_config_overclocking_page.py` should cover deep linking, compact layouts, light and dark modes, both languages, keyboard entry, focus and screen-reader labels, disabled actions, tab switches, close vetoes and cleanup. Follow the existing Proton page tests under Xvfb.
- **Hardware checks** should include AMD with Overdrive off and on, NVIDIA with and without writable offsets, an Intel or integrated GPU, dual GPUs and a VM without supported hardware. Verify explicit revert, automatic timeout, client exit, reconnect and retained settings after daemon restart on dedicated test systems. Confirm unrelated LACT settings remain intact.
- **Release gate.** Enable a control only after matching fixture and hardware tests pass. Ship monitoring first where testing is incomplete. Keep curve editing, fan controls and profile automation separate from the initial release.
