# Optional desktop integrations

InfinityConfig provides three optional Tweaks. InfinityApps provides a Multimedia
category and an Android support group at the end of System. Selecting an app
queues its installation for the existing Apply flow; nothing is installed merely
by opening either application.

## Bazzite sources

Implementation was checked against these upstream recipes on 2026-11-29:

- [Portal catalog](https://github.com/ublue-os/bazzite/blob/main/system_files/desktop/shared/usr/share/yafti/yafti.yml)
- [Media installers](https://github.com/ublue-os/bazzite/blob/main/system_files/desktop/shared/usr/share/ublue-os/just/88-bazzite-webapps.just)
- [DisplayLink](https://github.com/ublue-os/bazzite/blob/main/system_files/desktop/shared/usr/share/ublue-os/just/82-bazzite-apps.just)
- [CEC](https://github.com/ublue-os/bazzite/blob/main/system_files/desktop/shared/usr/share/ublue-os/just/81-bazzite-fixes.just)
- [Headphone surround](https://github.com/ublue-os/bazzite/blob/main/system_files/desktop/shared/usr/share/ublue-os/just/83-bazzite-audio.just)

InfinityOS uses Fedora DNF instead of Bazzite's rpm-ostree/ujust. DisplayLink uses
the same negativo17 packages with an enabled repository restricted to DisplayLink
and EVDI, preserving future driver updates without replacing multimedia packages.
The running kernel's development files and DKMS EVDI module are installed and
the module must load successfully. Secure Boot key enrollment may require a
manual step; this is reported as an incomplete setup, never bypassed.

CEC installs libCEC and v4l-utils, checks for a kernel or USB CEC adapter, and
enables a bounded systemd sleep service. TV standby runs before sleep and wake
runs after resume. Enabling the option does not immediately put the TV to sleep.
Disabling it only disables this integration. No SteamOS-specific services are used.

Headphone surround uses the same pinned Valve Steam Audio SADIE HRTF, verified
with SHA-256, and an eight-channel SOFA spatializer mixed to stereo. Fedora's
pipewire-module-filter-chain-sofa is installed. Only InfinityOS-owned configuration
files are removed on disable. Existing surround files are preserved. Sign out and
back in, then select Virtual Headphone Surround in Sound settings. Do not run
EasyEffects or JamesDSP alongside this sink.

## Multimedia

All 20 enabled Portal entries are represented:

| Installation | Applications |
| --- | --- |
| User Flatpak from Flathub | YouTube (`rocks.shy.VacuumTube`), Jellyfin (`org.jellyfin.JellyfinDesktop`), Plex HTPC (`tv.plex.PlexHTPC`) |
| Verified Crunchyroll AppImage | Crunchyroll (`aarron-lee/crunchyroll-linux`) |
| Shared verified StreamingServiceLauncher AppImage | Amazon Luna, Amazon Prime Video, Apple TV, Curiosity Stream, Disney Plus, HBO Max, Hulu, Netflix, Paramount Plus, Peacock, Sling TV, Spotify (TV), Vimeo, Xbox Cloud Gaming, YouTube Music, YouTube TV |

The existing VLC, mpv and native Spotify entries move to Multimedia without
changing their installation IDs. The Spotify TV entry remains separate. Each
streaming service receives a desktop launcher. Removing one launcher preserves
the shared binary and all profiles. Upstream generic AppImage filenames are
accepted only for the two specified projects on x64, and their size, SHA-256 and
ELF architecture are verified before installation. No sandbox-disabling flags
are added. These AppImages and Plex HTPC are unavailable on ARM64.

YouTube TV uses the launcher's supported `APP_URL` override for
`https://tv.youtube.com/`, because upstream's service identifier currently points
to a software listing. Service accounts, subscriptions and regional availability
remain the responsibility of the respective providers. GeForce Now is commented
out in Portal's category and is not added here.

## Android

[Waydroid's Fedora installation](https://docs.waydro.id/usage/install-on-desktops)
uses the official Fedora RPM and Waydroid OTA channels. InfinityApps additionally
loads Binder, initializes the VANILLA system/vendor images, restores SELinux
labels, configures only the Android bridge in firewalld when active, and enables
the container service. A root-owned readiness marker is written only after image
checks and successful service activation. Failure leaves the selection retryable.
Existing initialized images and Android data are retained without changing their
variant. Google Play and third-party ARM translation layers are not installed.

Fresh installations without a supported Mesa render device use the documented
[SwiftShader fallback](https://docs.waydro.id/faq/get-waydroid-to-work-through-a-vm).
Software rendering may be slower. Waydroid requires a Wayland session and Binder
support in the running kernel. Its desktop launcher calls `show-full-ui`, which
starts the user session without administrator prompts; failures are displayed in
a GTK dialog. Installation completes before the user launcher is created.

## Verification

`tests/test_portal_integrations.py` checks catalog completeness, architecture
guards, shared binary reuse, failed downloads, surround routing, CEC activation,
Android readiness, retry behavior and the privileged helper allowlist.
`tests/test_config_tweaks_page.py` exercises controls in the existing Fedora GTK
gate. Hardware acceptance still requires a DisplayLink dock, HDMI-CEC adapter,
audio output and an InfinityOS Wayland session with a supported kernel.
