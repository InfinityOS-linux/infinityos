# InfinityOS _02.1

<img src="assets/infinityos-logo.svg" width="112" alt="Infinity OS logo">

**Infinity OS is an independent Fedora Remix built for a polished, personal desktop.** Infinity OS pairs a writable GNOME system with a distinctive purple design, a fast drop-down terminal, a first-run application chooser, and integrated updates. It uses Fedora's familiar DNF package model, so the desktop remains easy to customize and maintain.

This repository is the source for the Infinity OS KIWI images, desktop configuration, InfinityApps, InfinityTerminal, InfinityUpdater, RPM packages, and build pipeline.

**InfinityOS _02.1** introduces Smoked glass navigation, a unified Sharecast display picker, optional desktop and microphone audio for online sharing, and new AI, Proton and Tweaks controls in InfinityConfig. It uses Fedora 45 and GNOME 51, with live ISO images for `x86_64` and `aarch64`. Visit the [download page](https://infinityos.eu/download) for published images, checksums, and installation instructions, and [News](https://infinityos.eu/news) for release changes.

**Infinity OS is an independent Fedora Remix. It is not provided, supported, or endorsed by the Fedora Project or Red Hat.** Official Fedora Linux is available at [fedoraproject.org](https://fedoraproject.org/).

## Start here

- [Download InfinityOS _02.1](https://infinityos.eu/download).
- [Join the InfinityOS Discord community](https://discord.gg/QA8N3XKsH8) for help, ideas, and release discussion.
- [Build an image](#build-an-image) from a committed source revision.
- [Fork and rebrand a distribution](docs/FORKING.md) or check the [InfinityOS name and logo guidance](TRADEMARKS.md).
- [Package and RPM repository guide](packages/README.md) for application builds and signing.
- [Third-party components](THIRD_PARTY.md) and [redistribution review](docs/REDISTRIBUTION.md) for sources, font licenses, codecs, and driver obligations.
- [Contributing](CONTRIBUTING.md) and [security reporting](SECURITY.md).

## Check the installation media

If Chroma cannot read the live image, verify the ISO checksum and choose **Check media** in the UEFI menu. If verification fails, write a verified ISO to another USB drive. **Recovery** shows boot diagnostics. The **Advanced Recovery Install** option on older Anaconda images is unavailable in Chroma.

## Security and privacy

InfinityOS scans files locally with **ClamAV** and **YARA**. ClamAV checks for known malware and YARA looks for patterns associated with threats such as cryptominers. Automatic scans run while the screen is locked and pause when you unlock it. Open **InfinityConfig → Security** to run a scan yourself, inspect a finding, or move a file into quarantine. Once you have seen a finding, it stays available for review without opening the window on every login.

We believe an operating system is personal and private. The InfinityOS team does not track users or collect personal data about how they use their desktop. Scanned files and findings stay on your computer.

## Android and Windows apps on your desktop

Choose **Android**, **Windows**, or both in **InfinityOS Welcome**, then start the selected installations with one click on the final screen. You can add either later from **InfinityApps → Windows & Android**.

- **Android** uses Droidloom on x86_64 and ARM64. Select **Add Google Play and Google services** during setup if you want the Play Store. Installed Android apps appear in the Android folder in the GNOME app grid.
- **Windows** uses WinBoat on x86_64. Choosing Windows in first-run setup or InfinityApps installs Docker Engine, Compose and FreeRDP, enables Docker at boot and adds your account to the `docker` group. This grants root-level access. Sign out and back in once, then open WinBoat to set up Windows. If WinBoat is already installed, use **InfinityApps → Windows & Android → Windows → Set up Docker** to repair Docker access without reinstalling Windows.

## What ships

| Area | Configuration |
| --- | --- |
| Base | Fedora 45 packages, DNF, Fedora Updates, RPM Fusion Free and Nonfree |
| Desktop | GNOME 51 with Orchis Purple Dark Compact by default and an optional Light mode, InfinityIcons in graphite and soft violet, a Bibata-based cursor theme with Infinity OS hand cursors, Infinity OS artwork, IBM Plex Sans, and a dark lock screen |
| Storage | Writable Btrfs root, rEFInd, and offline Snapper recovery points covering the system and `/var` |
| Applications | Firefox, GNOME Software, Flatpak with Flathub, Flatseal, mpv, Proview, InfinityApps, InfinityConfig, InfinityUpdater, and InfinityTerminal |
| Development | Zsh with Oh My Zsh and a compact purple Powerlevel10k prompt, Iosevka Term in InfinityTerminal |
| Gaming | [Infinity GameHub](#infinity-gamehub) (**Ctrl+Shift+G**), GameMode, MangoHud, Gamescope and gamepad support. Steam and Lutris are available through InfinityApps. |
| Hardware | Fedora Intel and AMD graphics support. NVIDIA setup selects the matching RPM Fusion driver and `nvidia-smi` from the GPU's PCI ID. |

Right-click a Flatpak in the application grid or inside a folder and choose **Set permissions** to open its page in Flatseal. You can also find Flatseal under **Utilities**. Opening the page leaves permissions unchanged.

## Screenshots and screen recording

Use **Super** (the Windows key or ⌘ on a Mac keyboard) with these shortcuts.

| Shortcut | Action |
| --- | --- |
| **Super+Shift+3** | Capture the full desktop and copy it to the clipboard. |
| **Super+Shift+4** | Drag a rectangle and release to capture it. Press **Esc** to cancel. |
| **Super+Shift+4**, then **Space** | Click a window to capture it. |
| **Super+Shift+5** | Open the recording toolbar. Choose a screen or region and click Record. Press the shortcut again during recording to stop. |
| **Ctrl+Super+Esc** | Stop an active screen recording. |

GNOME saves screenshots under **Pictures → Screenshots** and recordings under **Videos → Screencasts** by default. **Print Screen** still opens the screenshot toolbar, **Shift+Print Screen** captures the desktop, **Alt+Print Screen** captures the active window, and **Ctrl+Alt+Shift+R** opens the recording toolbar.

## Wallpapers

In **Settings → Appearance**, choose Infinity, Classic, Minimal, Space or GNOME. Light and dark versions share a tile. Open it for a full-screen preview, use the star to save a favorite or press **Esc** to leave your wallpaper unchanged. **Apply** follows the desktop light or dark style. **Recently used** keeps your last 12 selections.

The rotation menu cycles through the current collection every 15 minutes, hour or day. Apply one wallpaper to stop rotation. The download menu adds **Outer planets** or **Silk** on request. The downloader verifies the files against their release checksums and stores them in the user's data directory.

## Infinity GameHub

**Infinity GameHub is the built-in gaming overlay for the GNOME desktop.** Press **Ctrl+Shift+G** with your game in focus to check frame times, adjust game and voice chat volumes separately, or start a recording. Pin a small HUD to keep your counters visible while you play.

To save a highlight after it happens, open **Recording**, choose 30, 60 or 120 seconds, select **Start replay** and pick a window or display in GNOME. When you want to keep a moment, choose **Save clip**. The buffer keeps running, and you can watch the saved replay in **Clips**.

Use **1–6** to switch tabs and **Esc** or **Ctrl+Shift+G** to return to the game. Drag the title bar to reposition GameHub. The next session restores its relative position, independently of the pinned HUD. A Dusk Violet wave darkens the screen on open and recedes on close. Tabs slide and fade in over 165 ms. Both effects respect reduced motion and the desktop animation setting.

GameHub works over nested Gamescope windows. Standalone Gamescope sessions do not run the GNOME extension. When the built-in HDR launcher runs Gamescope on GNOME, InfinityOS selects the Steam Input layout for the focused Proton game. Switching away, locking or quitting restores normal Steam Input tracking. This leaves your desktop bindings and HDR settings unchanged.

- **Options → Customize** hides or restores tabs, Clips, Shortcuts, Sharecast and OBS. Hidden tabs keep their number assignments. Choose **Pinned mini GameHub** to set the size, layout, position, opacity and readings, including optional local mic and viewer indicators.
- **Options → Sharecast** opens Infinity Share or the existing wireless display picker. Approve viewers inside Infinity Share. GameHub shows the viewer count and can stop the session. Hiding Sharecast leaves active sessions running.
- **Options → OBS replay buffer** connects to a password-protected OBS WebSocket server on localhost port 4455. Start the buffer in OBS to enable **Save OBS replay** in Recording. GameHub discards the password after connecting and disconnects on screen lock.
- **Performance** tracks window updates, frame times, 1% and 0.1% lows, CPU and GPU load, temperature, clocks, power and memory. Switch the timeline between 30 seconds, one minute and five minutes. Hover to inspect a sample. Window FPS estimates compositor updates and can include generated frames. Use MangoHud to check game rendering separately. Missing counters appear as a dash. On systems with multiple GPUs the panel shows the busiest reporting card.
- **Recording** asks you to choose a window or display in GNOME. Desktop audio and the microphone are independent tracks. The microphone defaults to off. Choose an available encoder, resolution, rate and bitrate. AV1 requires MKV. Capture is 8-bit and does not preserve HDR metadata. Reopen the panel to pause, resume or stop, or press **Ctrl+Super+Esc** to finish. Clips go to the InfinityOS folder in Videos. Entire-display recordings can include the HUD and other windows.
- **Game audio only** in Recording requires a single verified stream from the focused game. It excludes other apps and the recording microphone. Chat mixed into the game itself can still be heard. Reopen GameHub to detect a changed stream. Sharecast audio settings are separate.
- **Instant replay** in Recording keeps approximately the last 30, 60 or 120 seconds. Choose a duration, press **Start replay** and select a source. Press **Save clip** or use a shortcut to export an MKV while buffering continues. Clips start on a keyframe and can take a few seconds to appear. Replay uses disk space in a private temporary directory in Videos/InfinityOS. Stopping discards the unsaved buffer. An abrupt crash can leave a hidden `.gamehub-*` directory. Replay and normal recording are mutually exclusive.
- **Shortcuts** (keyboard icon) lets you assign Ctrl+Shift or Ctrl+Alt plus a letter to opening Voice, Vesktop mute, Vesktop deafen, Discord’s local input block, push-to-talk, bookmarking and saving replays. All are off by default. Choose a binding and press Backspace to clear it or Esc to cancel. Active keys work across the unlocked desktop with the overlay closed. Avoid combinations you use elsewhere. Vesktop confirms delivery only. The Discord shortcut toggles one verified input stream.
- **Gamepad navigation** is optional in Shortcuts. Open GameHub with **Ctrl+Shift+G** first. Use the D-pad or left stick to move, A to select, B to back out, LB/RB for tabs and Y for Clips. On a slider, press A, move left or right in 5% steps, then press A or B to finish. Button names use Xbox positions. The SDL3 helper reads the first mapped controller while the panel is open. Pause your game first if it also responds to these controls.
- **Replay bookmarks** are MKV chapters. Assign **Bookmark replay** in Shortcuts to mark highlights while replay is running. To mark voice activity automatically, enable **Bookmark push-to-talk and auto mix activity** in Recording before starting replay. This adds a chapter when GameHub opens the selected microphone for push-to-talk or reduces game volume for chat playback. Automatic marks are spaced at least five seconds apart. Alerts and shared videos can trigger auto mix. Only saved clips retain marks. Anyone with the file can see chapter titles and times.
- **Clips** opens a local gallery of finished GameHub recordings and replays in Videos/InfinityOS. Browse four per page, open the folder or play a clip with your desktop video player. Previews and durations are generated locally for the current page. Choose the mark count to browse timestamps. Use your video player’s chapter controls to jump to a mark. Renamed files, unfinished captures and symbolic links are excluded.
- **LSFG** shows settings as soon as GameHub finds the [Lossless Scaling](https://store.steampowered.com/app/993090/) DLL. Save defaults without a focused game, or open a game to save a profile for its executable. Choose a model, multiplier, flow scale and output color settings. The FPS target is an estimate based on display refresh. Frame generation requires the [lsfg-vk Vulkan layer](https://lsfg-vk.dev/docs/installation/) and a game restart. Detection and saved profiles do not confirm active frame generation. GameHub edits only its own executable entries in the version 2 configuration. Manage conflicting profiles in lsfg-vk.
- **HUD** lets you pin a click-through strip, choose its corner or edge, change opacity and select counters. Enable **Gamepad** for UPower battery readings. Multiple controllers rotate, with priority for low batteries. A dash means no reading is available. Closing the panel discards history and stops the sensor helper unless you pin the HUD or keep a recording running.
- **Voice** (5) controls playback for the focused game and the selected chat app. Choose Vesktop or Discord. Block input silences only that app’s current microphone stream. Rejoining or switching devices can replace it, so check the new stream. Voice warns when a previously observed block is lost or cannot be verified. Select a playback stream with Choose if several are active. Ambiguous microphone streams stay unavailable. Desktop recordings may still include teammates. With a compatible [Vesktop shortcut socket](https://github.com/Vencord/Vesktop#global-keybinds), you can also toggle mute, toggle deafen or confirm leaving a call. Check the result in Vesktop. The official Discord client gets local mixer controls only.
- **Chat output** in Voice lets you preview a local destination with **Next output**. Choose **Move chat** to move only the selected app stream. Stop auto mix first. The system default stays unchanged.
- **Playback profiles** in Voice save the game and chat volume percentages for the recognized game executable name and selected client. Adjust the sliders, choose **Profile** and **Save mix**, then use **Apply mix** to recall those levels. Choose **Include music** to add the selected music player’s volume. **Undo** restores levels you have left unchanged since applying the profile. **Clear mix** forgets the preset. Stop auto mix before saving or applying. Choose individual playback streams when prompted. Games with identical executable names share a preset per client. Loading a profile leaves microphone access and mute states unchanged.
- **Push-to-talk** works on the selected Discord or Vesktop microphone stream. Assign a key in Shortcuts, choose the app on Voice and enable push-to-talk. This immediately blocks the app input. Hold the shortcut with GameHub closed to open the input for up to 30 seconds. Release and press again to continue after the time limit. Stopping leaves the input blocked. Use **Unblock input** to return to open voice. Check the client’s own mute and activation settings. Rejoining or switching devices can leave a new stream live. Re-enable the feature for the new stream.
- **Auto mix** in Voice monitors the selected chat playback locally while enabled. Choose a game stream and chat stream first if multiple streams are active. Chat audio, including alerts and screen shares, lowers game volume by 25% of its current setting. Volume returns after a short quiet interval or when you stop. Manual changes during attenuation take precedence. Audio samples are discarded immediately. Both voice features start off and stop on lock.
- **Media** (6) shows the current track from an MPRIS player. Use the top arrows to choose a player. Skip, pause, resume, seek or change player volume when supported. Cover art comes from local files or the existing desktop cache. Under System output, browse available devices and press Switch to change the desktop default. This can affect every app following that output, including a desktop recording.

## Performance defaults

Infinity OS uses compressed zram swap sized to half of RAM, capped at 16 GiB, with zstd compression. This follows Bazzite's desktop configuration and works with the writable Fedora image and normal DNF updates. The image also raises inotify limits for large game libraries and development projects and enables TCP path-MTU probing when a connection encounters a black hole. Nobara-inspired udev rules select `none` for NVMe, `mq-deadline` for SATA SSDs and eMMC, and `bfq` for rotating SATA disks. These rules apply only to whole disks; unsupported device types keep the kernel's choice.

GameMode, MangoHud, Gamescope, TLP, and the existing bounded `vm.max_map_count` setting remain in place. No OSTree or immutable root is used.

**Power modes** start at Performance on AC and Balanced on battery. With TLP automatic switching enabled, choose a mode in GNOME Quick Settings or Settings → Power while plugged in, then choose a mode on battery. InfinityOS remembers each choice across restarts for the whole machine. Changes made with `tlpctl set` work too. Temporary application requests do not change these preferences. Explicit TLP profile assignments in `/etc/tlp.conf` or custom `/etc/tlp.d/*.conf` files take priority. To reset both saved choices, remove `/var/lib/infinityos-power-profiles/profiles.conf` and restart.

**InfinityOS Welcome** opens on the first GNOME login after installation. It follows the desktop language (English or Polish), connects online accounts, and installs the Android, Google Play, Windows and TV options you select on its final page. Open **InfinityOS Welcome** from the System folder in the app grid to run it again, or use `infinity-welcome --preview` to try the package selections.

**InfinityApps** groups optional software under AI, System, Gaming, Creative, Office, and Programming. You choose applications and press **Apply** before installation starts. The choices include Steam, Epic Games Launcher Preview, Heroic, Lutris, Prism Launcher, creative tools, EuroOffice, OpenRazer, VS Code, Docker CE, Codex, Claude, and Antigravity. On x86_64, Epic's native Linux launcher is downloaded from Epic's Debian package and extracted into the user's application directory. The Battle.net row opens its interactive installer in Lutris. The AI category links to **InfinityConfig → Local Models**. The progress bar shows the current operation, download percentage and remaining bytes when the source reports them. Its source and RPM specification live in [`packages/infinity-setup`](packages/infinity-setup).
On ARM64, the Steam choice installs Valve's native public beta client; game compatibility depends on the machine's graphics stack and any needed FEX or Proton setup.
Steam TV Mode reserves tty1 exclusively, including on systems using KMSCon, and drops inherited PAM capabilities before starting its session bus and compositor. Seat access uses systemd-logind. On x86_64, Steam uses RPM Fusion's native RPM with 64-bit and 32-bit graphics libraries; see [Steam packaging](#steam-packaging). The first Steam launch may take longer while the client downloads and installs its updates.

**InfinityConfig** opens from the application grid when needed. Its Design tab lets you resize the cursor and dock from 20% to 200%, with the shipped sizes at 100%. You can also set natural scrolling independently for the mouse and touchpad. Tweaks opens system tools and diagnostics. The AI section separates Local models and Online models. Tools includes Proton and Overclocking. System groups Backups and Security. It uses the same visual language as InfinityApps and is packaged in [`packages/infinity-config`](packages/infinity-config).

**Local models** lets you choose Ollama or llama.cpp for InfinityTerminal. Both share the Ollama library and keep separate settings. llama.cpp reads supported text GGUF files directly and adds CPU thread and GPU offload controls. Use **Download Center** to browse the suggested Qwen and Gemma repositories or search Hugging Face for public, single-file GGUF models. Recommendations estimate memory use from file size, RAM and reported GPU memory. Ollama must support the model architecture. The download is staged in `~/.cache/infinityos/gguf` and verified against the file checksum before import. Choose a custom download folder to retain GGUF files after import. Paused downloads resume in their original folder. [Local model settings and cleanup](docs/infinityconfig-ai.md#local-models). Allow space for both copies during import. First use sets up Ollama and OpenCode if necessary.

Under **My Models**, import a GGUF file or choose **Set active**. Downloading, importing and deactivating keep the other files. Adjust context, response length and temperature under **Settings**. New Infinity AI sessions use the selection. Existing tabs stay open. Turn off **Pin Infinity AI in InfinityTerminal** to launch manually from **Open in Terminal**. Removing an inactive model deletes its listed variants from the shared Ollama service for all users.

InfinityApps opens automatically once after installation; after you close it, you can reopen it from the application grid. The interface follows the session language (Polish and English are bundled). If RAMDrive contains files, GNOME's restart confirmation appears in the upper-right corner with **Remove & Restart** and **Save files**. Saving moves the files to **Saved Files** on the Desktop before restarting; a failure stops the restart. Escape cancels before an operation starts. A crash or hard reset leaves RAMDrive contents intact. See [RAMDrive restart choices](docs/ramdrive-restart.md).

**InfinityTerminal** uses a patched Ghostty renderer and defaults to Iosevka Term. Press **Super+T**, click the handle below the clock, or drag the handle to reveal it. It also opens from the application grid. The configurable strip above the terminal offers hardware readings and widgets such as weather, timers, network traffic, and world clocks. Click a tile for its controls, drag its body to reorder it, or right-click for [layout and widget settings](docs/terminal-hardware-monitor.md). The first shell tab stays pinned; Codex and Claude gain pinned tabs when their CLI tools are installed. By default, a selected local model adds a leftmost Infinity AI tab; its context menu opens a separate edit-enabled agent tab. The terminal source and package live in [`packages/infinity-terminal`](packages/infinity-terminal), with the renderer patch in [`ghostty`](ghostty).

Double-click a shell, Python, or other supported script in Files or on the desktop to open it in a new InfinityTerminal tab. Executable scripts run immediately in their own directory. For files without execute permission, type **y** and press **Enter** to run once. Press **Enter** after the script finishes to close the tab. To edit a script, right-click and choose **Open With**.

At the Zsh prompt, **Shift+Arrow** selects command text, **Ctrl+Shift+Left/Right** selects whole words, and typing, pasting, or Backspace replaces the selection. **Alt+C** copies it to the system clipboard; **Alt+Up/Down** searches command history by the prefix already typed. Ghostty also provides **Ctrl+Shift+F** for scrollback search, **Ctrl+Shift+P** for its command palette, and **Ctrl+Shift+Page Up/Down** to jump between prompts. In terminal output, select text with the pointer first, then Shift+Arrow extends that selection.

Chroma works offline on x64 and ARM64. It uses the graphics drivers bundled with the live system. Install any required proprietary NVIDIA driver separately after setup. Test graphics on the live desktop first.

InfinityOS driver setup includes `nvidia-smi` for current, 580xx, 470xx and 390xx RPM Fusion drivers. On existing installations, normal system updates also request the matching utility when RPM Fusion is enabled and DNF installs recommended packages. Run `nvidia-smi` in a terminal to see the GPU and driver version.

GNOME starts with desktop icons, AppIndicator support, dynamic Blur My Shell, and the Window Is Ready notification remover. Locking the session uses the native GNOME lock screen. WACK Shell puts the Infinity logo on the panel's overview button. The signed `gnome-rounded-blur` helper fixes dynamic blur corners; its COPR repository is restricted to that package. Titlebars show minimize and maximize buttons. **Alt+Tab** switches to the last window you used. Release **Alt** and press **Alt+Tab** again to switch back. Hold **Alt** and tap **Tab** to cycle through more windows, or add **Shift** to go backwards. Firefox keeps **Ctrl+T** for a new tab. Location Services start enabled, and automatic problem reporting starts disabled.

Open **Quick Settings → Sharecast → Share online** to [share a screen, window, webcam or video file](packages/sharecast/README.md) with up to four people in their browsers. Send one link privately and verify each viewer’s code before approving them.

Open **Quick Settings → Sharecast** to look for wireless displays with [FluxCast](https://github.com/IlyaP358/fluxcast). Select a receiver and choose which display to share in the GNOME prompt. Open the same menu to stop casting. Miracast needs a Wi-Fi adapter with Wi-Fi Direct support. DLNA and Chromecast need a compatible receiver reachable on the local network.

The desktop extensions and their default settings ship in the signed `infinityos-shell-extensions` RPM. Its source includes Infinity OS modifications and pinned Fedora 45 snapshots for GPaste, AppIndicator Support, Blur My Shell, User Themes, and V-Shell, plus a GNOME 51 compatible Caffeine release. Fedora package updates cannot replace those extension files independently; Infinity OS updates them together after compatibility checks. InfinityUpdater detects and installs newer signed extension RPMs through the normal system update flow; log out and back in to load the new extension code. User overrides in dconf remain possible.

The extension RPM pins the tested GNOME Shell major version, and GitHub's RPM workflow checks every enabled extension's metadata before publishing. If an extension prevents the desktop from loading, log in on a text console and run `infinityos-shell-recover --list`, then `infinityos-shell-recover --disable UUID`. `--disable-all` provides a minimal session; `--restore-defaults` restores the packaged selection. Run these commands as the affected user, without sudo.

On a Lenovo LOQ 15ARP9 (83JC) with NVIDIA graphics and NVMe storage, try **Infinity Config → Tweaks → Hardware → NVIDIA sleep fix for Lenovo LOQ** if waking from sleep fails on battery or AC power. Enable it, authorize the change, then restart and choose **Launch system**. This also replaces the temporary LOQ test entries. Save your work before testing sleep. If battery use increases or the problem persists, disable the fix and restart.

The fix requires suspend-to-idle and NVIDIA S0ix support. Normal boots use NVIDIA S0ix with an 8192 MiB video memory threshold, `pcie_aspm=off` and `nvme_core.default_ps_max_latency_us=0`. Recovery and Backups keep their original options. Disabling the fix preserves any previous S0ix setting. If you enabled the old Infinity Config tweak, you can separately remove it under **Previous NVIDIA sleep setting** while the LOQ fix is off.

Infinity Config's Tweaks tab opens Extensions, system settings and Updates. It can save a private diagnostic JSON report under `~/.local/state/infinityos/diagnostics/`; the report contains package versions, GNOME and backup state, but no logs, hostname, network identifiers or account names. It lists enabled packaged extensions and only a count of other extensions. The full boot audit in `docs/installation-smoke-test.md` requires sudo.

**RAMDrive** keeps its files in a protected folder and offers a removable shortcut on the Desktop plus a bookmark in Files. Deleting the Desktop shortcut leaves the files and Files bookmark intact; the shortcut stays removed on later logins. Existing Desktop RAMDrive files move to protected storage on the first login after upgrading. The storage folder itself cannot be removed by a regular user. Its contents are deleted during an orderly shutdown or reboot. The folder uses disk storage so files remain recoverable after a crash or forced reset; it is not a `tmpfs` RAM disk.

## Packages and updates

InfinityUpdater downloads system RPM updates during the desktop session and installs the prepared transaction after restart, before ordinary services start. Immediately before installation, it requires a complete Snapper recovery point covering the system and `/var`. If backup creation fails, installation does not start. The rEFInd **Backups** entry creates and restores these recovery points; InfinityConfig lists and deletes them. `/home`, the EFI system partition, and device firmware are outside the backup. See [Recovery](docs/recovery.md) for the supported layout and restore process.

Packages explicitly skipped by DNF because of dependency compatibility appear in a separate **Waiting for compatibility** group. They are excluded from the available-update count until they become installable. Failed repository downloads receive one metadata refresh and retry; failures remain visible and preserve the existing pending update. See [Updater recovery](docs/updater-recovery.md) for manual recovery commands.

Fedora and Fedora Updates provide the base system. RPM Fusion provides multimedia codecs and nonfree hardware packages. The desktop includes GNOME Software for applications, mpv as the default video player, Proview as the default PDF and image viewer, and InfinityUpdater for periodic RPM and Flatpak update checks. GNOME Software's own update checks are disabled to avoid duplicate notifications. It also includes FFmpeg, GNOME Files archive integration, UnRAR, 7-Zip, TLP, and animated InfinityIcons folders and Bin. IBM Plex Sans is the default from the installer and login screen through the desktop. Microsoft Core Fonts are downloaded and checksum-verified on the installed machine after network access is available; their font files are not distributed in the image. Infinity OS builds `infinity-setup` and `infinity-terminal` as signed RPMs and publishes them through its own DNF repository. See [`packages/README.md`](packages/README.md) for the build, signing, and release flow. Docker CE uses Docker's official Fedora repository when selected in InfinityApps.

### InfinityIcons app artwork

The [app artwork](packages/infinityos-shell-extensions/app-icons) pairs the
graphite and lavender folder finish with full-color symbols. InfinityLauncher
and the live installer keep their original artwork. To regenerate the app PNGs, run
`python3 packages/infinityos-shell-extensions/infinity_icons.py root/usr`.

### mpv Chroma controls

Opening a video from Files or the app grid shows a floating Chroma panel.
Move the pointer to reveal it. Drag the timeline to seek and use the audio,
subtitle and playlist buttons to open mpv's own selectors. Right-click the
speed control to return to normal speed. Delete cycles controller visibility.

The original InfinityOS Lua controller follows the [ModernX](https://github.com/cyl0/ModernX)
layout. Command-line playback keeps the stock controller. To use the stock
controller in desktop launches too, set `enabled=no` in
`~/.config/mpv/script-opts/infinity-chroma.conf`. Explicit `--osc` choices,
`osc=no` and an existing `script-opts/osc.conf` take precedence.

### Firefox appearance

InfinityOS Compact follows Firefox’s system theme in light and dark mode. It styles the tab strip, toolbar, menus and Firefox Home. Firefox keeps control of the search engine, shortcuts and wallpaper picker. Private windows keep their distinct browser colors.

The desktop defaults RPM installs the styles on new systems and upgrades. At graphical login a per-user service prepares the first native Fedora Firefox profile, or links the styles into existing standard profiles. It leaves alternate themes, custom stylesheets, user.js files and external profiles alone. Firefox loads the styles after a full restart. On an existing profile, a temporary user.js enables stylesheet loading once and is removed at login after Firefox saves the preference.

Run `infinityos-firefox-theme --disable` to remove the managed links and opt out of future setup, or `infinityos-firefox-theme --enable` to opt in again. Restart Firefox after either change. These styles depend on Firefox's internal UI and may need adjustments with new Firefox releases.

On new installations, Firefox installs [uBlock Origin](https://addons.mozilla.org/firefox/addon/ublock-origin/) from a local copy on first launch. The live session and Chroma installer leave the extension inactive. Existing installations keep their Firefox settings and extensions.

Firefox enables Encrypted Media Extensions through an unlocked system policy and obtains supported Widevine modules from Mozilla/Google on compatible platforms. Firefox remains the default browser. Chrome is available as an optional InfinityApps selection and is not installed automatically. Infinity OS does not redistribute CDM binaries. PlayReady and FairPlay are not provided as general-purpose Linux desktop browser modules. Streaming services can impose their own browser, resolution, or hardware requirements.

The image build requires the Infinity OS RPM repository to be published and reachable. GitHub Actions publishes it after a successful build on `main`. Third-party GitHub applications are not republished in the Infinity OS RPM repository. InfinityUpdater separately checks supported GitHub RPM and AppImage applications installed through InfinityApps, alongside RPM, Flatpak, and firmware updates.

## Build an image

Run the [Infinity OS versus Fedora regression gates](docs/infinityos-delta-tests.md)
after source changes and after each new ISO build.

Use a Fedora 45 host with the target CPU architecture and Btrfs ACL support. Install KIWI and its system dependencies:

```sh
sudo dnf install kiwi kiwi-systemdeps distribution-gpg-keys erofs-utils dosfstools xorriso isomd5sum bsdtar
```

Commit all image and application changes first. Publish all [required Infinity OS RPMs](packages/source-stamped-rpms.txt)
from that same commit before starting an image build. The wrapper records the
commit in the image, uses a fresh archive of that commit as its KIWI description,
and stops if any installed Infinity OS RPM comes from another commit. It also
rejects uncommitted changes. Previously prepared KIWI roots are not release
inputs; `kiwi-ng system create` on an old root can reproduce old applications.

Each build resolves the latest stable Proview and Iosevka releases, requires upstream SHA-256 digests, and stages their matching license files. Exact versions, download URLs, and checksums are recorded inside the image at `/usr/share/infinityos/upstream-versions.json`. Resolution failure stops the build instead of falling back to an older release.

Build the intermediate live ISO from the repository root in a disposable Fedora builder:

```sh
sudo ./kiwi-build --kiwi-file=InfinityOS.kiwi --image-type=iso \
  --image-profile=Infinity-GNOME-Live --output-dir=/var/tmp/infinityos-iso
```

To add Chroma to this base, use the same builder and checkout. The release workflow runs this step on both architectures. Only the resulting ISO in the Chroma output directory includes the installer.

```sh
sudo dnf install mtools tar zstd util-linux diffutils findutils
if [ "$(uname -m)" = x86_64 ]; then
  sudo dnf install grub2-tools grub2-efi-x64 shim-x64 pesign
fi
mkdir /var/tmp/infinityos-chroma
sudo env GITHUB_SHA="$(scripts/infinityos-source-revision)" installer/beta/pc/from-release \
  /var/tmp/infinityos-iso-build/*.iso /var/tmp/infinityos-chroma
```

The wrapper checks the media checksum, embedded EROFS filesystem, source
revision, required RPM revisions, and essential desktop files before accepting an
Infinity OS ISO. Run `sudo scripts/verify-infinity-iso IMAGE.iso` on the intermediate image. Verify the final ISO against its generated SHA-256 file after copying it. An ISO from an old prepared root fails
this check. On Fedora 45 the wrapper also prepares a fresh bootstrap root with
Fedora DNF before KIWI installs the rest of the live image, so RPM `sysusers`
hooks have their interpreter available. It also stages the Fedora, RPM Fusion,
Infinity OS, and COPR signing keys before KIWI validates package repositories.
An existing output directory is refused.

Build a writable disk image:

```sh
sudo ./kiwi-build --kiwi-file=InfinityOS.kiwi --image-type=oem \
  --image-profile=Infinity-GNOME-Disk --output-dir=/var/tmp/infinityos-disk
```

The wrapper runs [`scripts/finalize-infinity-disk`](scripts/finalize-infinity-disk)
after an OEM build. KIWI uses its `custom` bootloader mode and does not install
systemd-boot in the disk image. The finalizer checks the embedded revision and applications,
then installs rEFInd, writes the Btrfs recovery entry, and fixes permissions
on the Btrfs root subvolume so desktop services can start. The resulting RAW disk has a 2 GB EFI partition and Btrfs `root`,
`home`, and `var` subvolumes. Building `x86_64` requires an x86_64 Fedora host or CI runner.

The rEFInd **Backups (Btrfs)** entry opens a text console for listing, creating, deleting, and restoring complete system recovery points. Snapshots are stored in the separate `infinityos-snapshots` Btrfs subvolume, so they remain available after a restore. The first boot sets this up and switches normal boot entries to the Btrfs default root; subsequent kernel entry changes refresh Backups automatically. A restore first saves the current system and `/var`, prepares writable copies of the selected recovery point, and switches the default root and its matching `/var`. `/home` is preserved. Older root-only or incomplete backups cannot be selected. Previous roots and service data remain on disk for recovery.

The [Chroma installer](installer/beta/pc/README.md) shares one read-only system image with the live desktop on both x64 and ARM64. Both require UEFI and use rEFInd with Secure Boot off. Only x64 also supports Secure Boot via signed Fedora shim and GRUB. The first-login wizard offers optional Wi-Fi setup before online accounts.

## Project layout

- [`InfinityOS.kiwi`](InfinityOS.kiwi), [`repositories/`](repositories), and [`teams/`](teams) define image profiles and package sources.
- [`root/`](root) contains files placed in the image, including GNOME defaults, themes, extensions, and artwork.
- [`config.sh`](config.sh) applies image configuration and enables system services.
- [`packages/`](packages) contains the Infinity OS application, repository, wallpaper, RAMDrive, and desktop extension RPMs.
- [`tests/`](tests) contains source, application, native GNOME, GTK, package compatibility, ISO, and Btrfs recovery checks.

## Legal overview

### Protecting the InfinityOS identity

The InfinityOS name and infinity logo help people recognize our official images, updates and support channels. We welcome forks, including commercial distributions. If you publish a modified release, please give it a distinct name and logo and say who maintains it. You can describe it as “based on InfinityOS”. Avoid presenting your build as an official release or implying our endorsement.

Reviews, screenshots and tutorials can refer to InfinityOS by name. When mirroring an unchanged image, identify the mirror and link to our [official downloads and checksums](https://www.infinityos.eu/download). Our [name and logo guidance](TRADEMARKS.md) leaves the software and artwork licenses unchanged. See the [branding map](BRANDING.md), [artwork licenses and credits](ARTWORK-LICENSE.md) and [fork checklist](docs/FORKING.md).

### Sources and licensing

Infinity OS is based on Fedora's [KIWI descriptions](https://forge.fedoraproject.org/releng/kiwi-descriptions) from the `f44` branch, ported to Fedora 45 in this branch. Project-authored and Fedora-derived build code follows GPL-3.0-or-later in [`LICENSE`](LICENSE); bundled software, fonts, icons, and artwork retain their own licenses. See [`THIRD_PARTY.md`](THIRD_PARTY.md) for component attribution. The image definition requests `generic-release`, `generic-logos`, and `generic-release-notes` in place of Fedora's identity packages. Review the finished image's package manifest for each new release. The [redistribution review](docs/REDISTRIBUTION.md) records the Fedora Remix, RPM Fusion, codec, NVIDIA, font, and Proview conditions relevant to a release from Poland.

### Windows and Android trademarks

Windows is a Microsoft product. Windows and the Windows logo are trademarks of the Microsoft group of companies. Android is a trademark of Google LLC. Google Play is also a trademark of Google LLC. InfinityOS is an independent project. Neither company sponsors or endorses these integrations. See the [platform notices and Android robot attribution](THIRD_PARTY.md#windows-and-android-trademarks).

### Steam packaging

InfinityApps installs Steam from RPM Fusion on x86_64, together with 32-bit and
64-bit Mesa DRI, Vulkan Freeworld and VA-API Freeworld libraries. If an RPM Fusion
NVIDIA driver is installed, its matching 32-bit libraries are installed too.
Steam TV Mode starts the same native client in Gamescope. ARM64 retains the
separate Valve ARM client. Proton versions managed by InfinityConfig are already
installed into the native Steam compatibility-tools directory.

When installing the RPM, Setup removes an existing Steam Flatpak only after the
RPM installation succeeds. It does not migrate Flatpak games or settings.

### HDR in Steam games

Enable HDR on your primary display in **Settings → Displays** before starting
the game. On x86_64 GNOME Wayland, native Steam automatically runs standard
Proton Windows games in fullscreen Gamescope at the current primary display
resolution. Select HDR in the game if needed. SDR content stays SDR. Games
already running need a relaunch after you change monitor modes.

Gamescope supplies each automatic Proton session with a private virtual display
description based on the compositor’s target peak and sustained brightness.
EDID rounding can make a 500-nit target appear as about 497 nits in a game.
Keep SDR white below the peak. On supporting compositors, **Use Game HDR
Calibration** applies to directly presented Windows PQ and scRGB content.
Gamescope effects that composite the image can change this path.

The launcher leaves native Linux titles, existing command wrappers, TV Mode,
mirrored displays and SDR desktops alone. It does not edit Steam profiles.
Remove a previous manual Gamescope command to use automatic resolution selection.
To bypass automatic HDR for a particular game, set its Steam launch options to
`INFINITYOS_STEAM_HDR=0 %command%`. To bypass it for the whole client, exit
Steam and run `INFINITYOS_STEAM_HDR=0 steam`.

Press **Print Screen** and turn on **HDR** next to the pointer button to
save and copy a 16-bit BT.2020/PQ PNG. The toggle appears for an HDR screen,
a window on that screen, or a selection overlapping it. It starts off for
each screenshot. Leave it off for a standard SDR PNG. The toggle is hidden
during recording.

For a full-monitor HDR screenshot from the terminal, run `mutter-hdr-capture screenshot.png`
and select an HDR display in GNOME's screen picker. For lossless video, run
`mutter-hdr-capture --seconds 10 --fps 15 recording.mkv`. Use a new filename.
Both commands require FFmpeg, preserve PQ and BT.2020, and exclude audio
and the pointer. The PNG has 16-bit channels from a 10-bit source. Video uses
10-bit FFV1 and can consume considerable disk space. Use an HDR-aware viewer.

Run `mutter-hdr-calibrate list` to compare display-reported brightness, saved
overrides and effective values. On built-in SDR-only panels with a measured
linear backlight, `mutter-hdr-calibrate extend CONNECTOR PEAK WHITE` reserves
available highlight range on AC power. Use measured nits and an SDR white level
below peak. This experimental option is off by default. Remove it with
`mutter-hdr-calibrate unextend CONNECTOR`.

After installing the update, restart the computer. If you also have Flatpak
Steam installed, launch the native client from **Steam (Desktop)** with Steam
fully closed. The integration uses the native client’s game launch shell and
preserves a preconfigured custom shell. Flatpak Steam is outside its scope.
