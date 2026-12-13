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

[Droidloom](https://github.com/denialwm/droidloom) replaces Waydroid at the end
of the System tab on both x64 and ARM64, with two toggles:

- **Droidloom** (`droidloom-runtime`, `droidloom-image`, `droidloom-base`):
  checks for kernel Binderfs support (including built-in Fedora Binderfs on
  x64 and ARM64) and a supported GPU (`amdgpu`, `i915`, `xe`, `nvidia`,
  Qualcomm `msm`, or Arm Mali `panthor`/`panfrost`), verifies every archive
  size and SHA-256 digest against both the published repository database and
  GitHub release metadata, installs Fedora runtime dependencies, stages files
  atomically, and runs `droidloom-package-helper setup` for the invoking
  desktop user within the single authorized Apply session.
- **Google Play for Droidloom** (`droidloom-gapps`): optional toggle that
  selects Droidloom automatically when enabled and installs the verified
  Google Play Store and Play services add-on onto fresh Android storage. If
  Android has already booted without Google Play, installation stops before
  downloading and leaves existing Android user data untouched.

Droidloom and Android Settings appear in the **Android** folder in GNOME's
app grid. Enabling Google Play adds Play Store to the same folder and pins it
to the dash. Droidloom's app catalog exports later-installed Android apps
with their own icons and the `X-Droidloom` category, which adds them to the
folder automatically.

Droidloom comes directly from the upstream package repository. On x86-64,
the installer requires [release 65 or newer](https://github.com/denialwm/droidloom/releases/tag/v0.1.0-65)
for the Gatekeeper fix. InfinityUpdater offers one **Droidloom** update for
an installed Android environment. The Android images remain upstream builds.

On NVIDIA, GNOME can reject linear buffers on the first frame even when
Android reports a successful boot ([upstream issue 122](https://github.com/denialwm/droidloom/issues/122)).
InfinityOS ships a matching presenter for release 66 on both architectures.
A systemd user generator checks the managed installation, forwarded NVIDIA
device and exact upstream binary before selecting it for every Android
shortcut. The presenter prefers GPU layouts only when the compositor uses
that same NVIDIA device. Other GPUs keep the normal buffer selection.
A changed upstream binary automatically uses its own presenter. When
updating the compatibility package, check both upstream binary hashes and
test Settings and Play Store on NVIDIA before publishing.

The Android base can have a different release number from the runtime.
The updater follows the image's declared dependency and updates Google Play
with the base only if it was already enabled. It verifies all required downloads
before stopping the cell, keeps Android user storage in place and leaves
normal launches independent of the network.

InfinityApps installs a Fedora SELinux policy for the Droidloom service.
After upgrading InfinityApps, an existing Droidloom installation may prompt for
administrator authorization on its next launch to apply this policy. The repair
keeps SELinux enforcing and preserves the existing Android and Google Play data.

## Verification

`tests/test_portal_integrations.py` checks catalog completeness, bundled icons,
architecture guards, shared binary reuse, failed downloads, surround routing,
CEC activation, Droidloom and Google Play readiness, built-in Binderfs
detection, fresh-storage checks and the privileged helper allowlist.
`tests/test_config_tweaks_page.py` and `tests/test_setup_page.py` exercise GTK
controls and bounded error dialogs in the Fedora GTK gate.
