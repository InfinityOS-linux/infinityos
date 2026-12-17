# InfinityTerminal widgets and hardware readings

The GNOME Shell controller reserves space above the Ghostty window for a widget strip. The strip follows the terminal slide, respects the selected monitor and full-height resizing, and disappears in overview or when the terminal closes. The client keeps its full input region; the strip does not cover terminal text.

## Using the strip

- Click a tile or activate it with the keyboard to open its own menu. Hardware tiles show the device and let you change sensors. Choosing a sensor already on the strip swaps the two positions.
- Drag the body of a tile left or right. A line marks where it will land. Hold it near either end to scroll when the row is wider than the terminal. The mouse wheel scrolls the row too.
- Right-click a tile or press the Menu key or Shift+F10 to manage the layout. Choose **Add widget**, **Add monitor**, **Move**, **Settings**, or **Remove**. Move skips hidden sensors. Selecting a checked source removes it, including an automatic alias for that device.
- Under **Settings**, toggle graphs, hide unavailable sensors, change sensor temperature units, or restore the default layout. Open **Widget preferences** and select **Widgets** to change the refresh interval (1–10 seconds), graph history (10–300 seconds), CPU TDP or custom time zone. You can also disable the strip there.

GSettings saves the layout and display preferences. Moving a tile keeps its existing history and running timers. The strip and menus follow the desktop light or dark theme.

## Readings and limits

- Temperatures, power, frequency and fans: Linux hwmon, with driver labels and stable physical device paths instead of volatile hwmon indexes. GPU device addresses appear on tiles.
- NVIDIA: optional `nvidia-smi` CSV query, identified by GPU UUID. Each GPU exposes its own temperature, graphics clock, power, configured power limit and VRAM. Driver-reported unsupported values become N/A. No NVIDIA dependency is installed on machines that do not need it.
- CPU frequency: mean cpufreq policy frequency, with `/proc/cpuinfo` fallback.
- CPU package power: readable hwmon sensors or a short RAPL energy interval, including counter wrap. RAPL permissions are not elevated. Unsupported or restricted sensors stay unavailable.
- RAM: MemTotal minus MemAvailable, in GiB. Disk tiles show used/total GiB for local mount points, including `/`.
- CPU TDP is **manually supplied from the CPU specification**, not inferred from power consumption. Zero means unknown. Driver power limits have separate labels. AMD APU power can include CPU and GPU; the underlying driver determines the scope.

The standard-library Python reader runs asynchronously outside GNOME Shell. It only runs while the strip is visible, never overlaps a previous sample, bounds NVIDIA queries to two seconds and the reader process to four seconds, and never writes hardware settings. Failed or removed sensors produce N/A and a graph gap. History is bounded and cleared on hiding/configuration changes. This requires `python3`, declared by the terminal RPM.

## Research

- [Linux hwmon ABI](https://docs.kernel.org/hwmon/sysfs-interface.html): optional attributes, millidegree temperatures, microwatt power, device discovery and fault indicators. Sensor names are not interchangeable across motherboard drivers.
- [AMDGPU monitoring](https://docs.kernel.org/gpu/amdgpu/thermal.html): temperature channels, clock units, power caps and combined APU power.
- [NVIDIA SMI](https://docs.nvidia.com/deploy/nvidia-smi/index.html): query fields, N/A support and stable UUID identification. NVML has a stronger compatibility guarantee; the existing driver utility avoids adding a Python binding dependency here.
- [GNOME Shell popup menus](https://github.com/GNOME/gnome-shell/blob/main/js/ui/popupMenu.js): modal menu lifecycle and GNOME 51 gesture-based input.

## Validation

Run `node --test tests/terminal-*.test.mjs`, `python3 -m unittest discover -s tests -p test_terminal_hardware.py`, and `glib-compile-schemas --strict --dry-run packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/schemas`.

Tests cover two GPUs, stable identity after enumeration changes, NVIDIA unsupported values, unit conversions, RAM, escaped mount paths, history gaps, TDP semantics, ordering, and reserved strip space while resizing. Existing terminal startup/gesture/lifecycle tests also run.

Run `bash tests/run_shell_smoke.sh` for the headless GNOME Shell integration checks, including virtual pointer drags in both directions and the Pomodoro button. Physical multi-GPU and multi-monitor setups, fractional scaling and persistence across logout still need release testing.

## Optional widgets

| Widget | On the tile | In the widget menu |
| --- | --- | --- |
| Stopwatch | Start, pause, resume, record a lap | Review the last five lap times and reset |
| Timer | Start, pause, resume, reset | Choose a duration or add one or five minutes |
| Pomodoro | Start, pause, resume, skip to the next phase | Set the focus duration, see completed rounds, restart the phase or reset the session |
| Network | Download and upload rates | Inspect live rates and choose a network interface |
| Battery | Charge level and estimated time | Check status and open power settings |
| World clock | Time and city | See the date, choose a time zone, toggle seconds or 12-hour time |
| Weather | Conditions icon, temperature and location | Check conditions and apparent temperature when available, or open Weather to set a location |

Timer and Pomodoro notify even while the strip is hidden. Removing either tile cancels its alarm. Pomodoro defaults to 25 minutes of focus with five-minute breaks and a 15-minute break after every fourth completed round. Skipping focus does not count as a completed round. The stopwatch continues across hiding or removing the tile. Timing state lasts for the Shell session.

Weather uses GNOME Shell's existing WeatherClient, sharing its location, permissions, units and provider data. Requests are limited to one every ten minutes. Hardware sampling stops after initial discovery if only widgets are selected. Battery uses UPower's DisplayDevice and shows when an estimate is unavailable.

Network defaults to all non-loopback interfaces from `/proc/net/dev`. Virtual interfaces may count forwarded traffic too. If a selected interface disappears, rates stay unavailable until it returns or another interface is selected. Hiding the terminal discards the baseline so reopening never averages in the hidden interval.

Application-grid and search activation of the running terminal is routed through
the extension's drawer controller, rather than letting Shell.App restore its
persistent window directly. The overview closes before the animated reveal;
widgets, placement and keyboard focus follow the same path as the shortcut.
Unrelated app activation and manual-pull motion keep their existing behavior.
The activation hooks and any pending overview callback are removed on teardown.
